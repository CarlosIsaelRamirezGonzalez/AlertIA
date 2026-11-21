"""Reparte el dataset limpio en las carpetas que necesita cada modelo.

A partir de `AlertIA-dataset/<clase>/*.jpg` (se ignora `Detectores de objetos/`) escribe `AlertIA-modelos/` con tres bloques:

- `prueba-final/<clase>/`: un 10 % de cada clase que NINGÚN modelo ve al entrenar. Sirve para la
  prueba de punta a punta del sistema completo (detector + escena + reglas).
- `escena/{train,val}/<etiqueta>/`: lo que entrena y valida el clasificador de escena (modelo 2).
  Las carpetas originales se traducen a las etiquetas del modelo (Golpe, Patada y Forcejeos → `pelea`).
- `detector/ronda-1/<clase>/` y `detector/ronda-2/<clase>/`: imágenes para etiquetar con cajas
  (modelo 1). La ronda 1 lleva hasta `--round-size` imágenes por clase; el resto va a la ronda 2.

El reparto es determinista: depende de una huella del nombre del archivo, no del orden del disco ni
del azar, así que correrlo dos veces da el mismo resultado. Nunca toca la carpeta de origen.

Uso:
    python split_models.py AlertIA-dataset --output AlertIA-modelos
"""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

from pydantic import BaseModel, Field

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}

# Carpeta del dataset limpio → etiqueta del clasificador de escena.
SCENE_LABELS: tuple[tuple[str, str], ...] = (
    ("Arma blanca", "arma"),
    ("Arma corta", "arma"),
    ("Arma larga", "arma"),
    ("Encañonamiento", "arma"),
    ("Ataque de perro", "ataque_perro"),
    ("Choques", "choque"),
    ("Forcejeos", "pelea"),
    ("Golpe", "pelea"),
    ("Patada", "pelea"),
    ("Poses amenazantes", "pose_amenazante"),
    ("Incendio", "incendio"),
    ("Persona herida", "persona_herida"),
    ("Normalidad", "normalidad"),
)

# Carpetas cuyas imágenes se etiquetan con cajas para el detector.
DETECTOR_SOURCES: tuple[str, ...] = (
    "Arma blanca",
    "Arma corta",
    "Arma larga",
    "Encañonamiento",
    "Incendio",
    "Persona herida",
    "Ataque de perro",
    "Choques",
    "Normalidad",
)


class SplitConfig(BaseModel):
    """Proporciones y tamaños del reparto.

    Attributes:
        final_test: Fracción de cada clase reservada para la prueba final.
        scene_val: Fracción (de lo que queda) para validar el clasificador de escena.
        round_size: Imágenes por clase en la primera ronda de etiquetado del detector.
    """

    final_test: float = Field(default=0.10, ge=0, lt=1)
    scene_val: float = Field(default=0.20, ge=0, lt=1)
    round_size: int = Field(default=300, ge=1)


class ClassSplit(BaseModel):
    """Cuántas imágenes de una clase fueron a cada carpeta.

    Attributes:
        folder: Carpeta de origen en el dataset limpio.
        scene_label: Etiqueta del clasificador de escena.
        final_test: Imágenes en la prueba final.
        scene_train: Imágenes para entrenar el clasificador de escena.
        scene_val: Imágenes para validarlo.
        detector_round_1: Imágenes para la primera ronda de cajas.
        detector_round_2: Imágenes para la segunda ronda.
    """

    folder: str
    scene_label: str
    final_test: int = 0
    scene_train: int = 0
    scene_val: int = 0
    detector_round_1: int = 0
    detector_round_2: int = 0


class SplitReport(BaseModel):
    """Resumen del reparto, se guarda junto a las carpetas.

    Attributes:
        source: Carpeta de origen.
        output: Carpeta escrita.
        config: Proporciones usadas.
        classes: Detalle por clase.
    """

    source: str
    output: str
    config: SplitConfig
    classes: list[ClassSplit]


def fraction_of(path: Path) -> float:
    """Huella estable del archivo convertida a un número entre 0 y 1.

    Args:
        path: Archivo de imagen.

    Returns:
        Número en [0, 1) que siempre es el mismo para el mismo nombre.
    """
    digest = hashlib.sha1(path.name.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") / 2**32


def list_images(folder: Path) -> list[Path]:
    """Imágenes de una carpeta, en orden fijo.

    Args:
        folder: Carpeta de una clase.

    Returns:
        Rutas ordenadas por nombre.
    """
    return sorted(path for path in folder.iterdir() if path.suffix.lower() in IMAGE_SUFFIXES)


def copy_to(images: list[Path], destination: Path) -> int:
    """Copia imágenes a una carpeta, creándola si hace falta.

    Args:
        images: Archivos a copiar.
        destination: Carpeta destino.

    Returns:
        Cuántas se copiaron.
    """
    destination.mkdir(parents=True, exist_ok=True)
    for image in images:
        shutil.copy2(image, destination / image.name)
    return len(images)


def split_class(folder: Path, scene_label: str, output: Path, config: SplitConfig) -> ClassSplit:
    """Reparte una clase del dataset limpio en las carpetas de cada modelo.

    Args:
        folder: Carpeta de la clase en el dataset limpio.
        scene_label: Etiqueta que recibe en el clasificador de escena.
        output: Carpeta raíz de salida.
        config: Proporciones del reparto.

    Returns:
        Conteo de imágenes por destino.
    """
    result = ClassSplit(folder=folder.name, scene_label=scene_label)
    images = list_images(folder)

    # 1. Prueba final: se aparta antes que nada y no vuelve a usarse.
    final_test = [image for image in images if fraction_of(image) < config.final_test]
    remaining = [image for image in images if fraction_of(image) >= config.final_test]
    result.final_test = copy_to(final_test, output / "prueba-final" / folder.name)

    # 2. Clasificador de escena: lo restante se parte en entrenamiento y validación.
    # Se reescala la huella al rango restante para que la validación también quede estratificada.
    def rescaled(image: Path) -> float:
        return (fraction_of(image) - config.final_test) / (1 - config.final_test)

    val = [image for image in remaining if rescaled(image) < config.scene_val]
    train = [image for image in remaining if rescaled(image) >= config.scene_val]
    result.scene_train = copy_to(train, output / "escena" / "train" / scene_label)
    result.scene_val = copy_to(val, output / "escena" / "val" / scene_label)

    # 3. Detector: las mismas imágenes restantes, en rondas de etiquetado.
    if folder.name in DETECTOR_SOURCES:
        round_1 = remaining[: config.round_size]
        round_2 = remaining[config.round_size :]
        result.detector_round_1 = copy_to(round_1, output / "detector" / "ronda-1" / folder.name)
        result.detector_round_2 = copy_to(round_2, output / "detector" / "ronda-2" / folder.name)
    return result


def split_dataset(source: Path, output: Path, config: SplitConfig) -> SplitReport:
    """Reparte el dataset completo y escribe el reporte.

    Args:
        source: Dataset limpio (`AlertIA-limpio`).
        output: Carpeta a crear (`AlertIA-modelos`).
        config: Proporciones del reparto.

    Returns:
        Reporte con los conteos por clase.
    """
    if output.exists():
        raise SystemExit(f"{output} ya existe; bórrala o elige otra carpeta de salida.")
    classes: list[ClassSplit] = []
    for folder_name, scene_label in SCENE_LABELS:
        folder = source / folder_name
        if not folder.is_dir():
            print(f"aviso: no existe {folder}, se omite")
            continue
        classes.append(split_class(folder, scene_label, output, config))
    report = SplitReport(source=source.name, output=output.name, config=config, classes=classes)
    (output / "reparto.json").write_text(json.dumps(report.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def print_report(report: SplitReport) -> None:
    """Muestra el reparto en una tabla.

    Args:
        report: Resultado del reparto.
    """
    header = f"{'clase':<20}{'escena':<18}{'final':>6}{'train':>7}{'val':>6}{'ronda1':>8}{'ronda2':>8}"
    print(header)
    print("-" * len(header))
    for item in report.classes:
        print(
            f"{item.folder:<20}{item.scene_label:<18}{item.final_test:>6}{item.scene_train:>7}"
            f"{item.scene_val:>6}{item.detector_round_1:>8}{item.detector_round_2:>8}"
        )
    totals = ClassSplit(
        folder="total",
        scene_label="",
        final_test=sum(item.final_test for item in report.classes),
        scene_train=sum(item.scene_train for item in report.classes),
        scene_val=sum(item.scene_val for item in report.classes),
        detector_round_1=sum(item.detector_round_1 for item in report.classes),
        detector_round_2=sum(item.detector_round_2 for item in report.classes),
    )
    print("-" * len(header))
    print(
        f"{totals.folder:<20}{'':<18}{totals.final_test:>6}{totals.scene_train:>7}"
        f"{totals.scene_val:>6}{totals.detector_round_1:>8}{totals.detector_round_2:>8}"
    )


def main() -> None:
    """Punto de entrada."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, help="dataset limpio (AlertIA-limpio)")
    parser.add_argument("--output", type=Path, default=Path("AlertIA-modelos"), help="carpeta a crear")
    parser.add_argument("--final-test", type=float, default=0.10, help="fracción para la prueba final")
    parser.add_argument("--scene-val", type=float, default=0.20, help="fracción de validación del clasificador de escena")
    parser.add_argument("--round-size", type=int, default=300, help="imágenes por clase en la ronda 1 del detector")
    args = parser.parse_args()
    config = SplitConfig(final_test=args.final_test, scene_val=args.scene_val, round_size=args.round_size)
    report = split_dataset(args.source, args.output, config)
    print_report(report)
    print(f"\nreporte: {args.output / 'reparto.json'}")


if __name__ == "__main__":
    main()
