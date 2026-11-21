# Plan de modelos de AlertIA

Rama `AI-develope`. Aquí se concentra y documenta el paso del clasificador único (`Aria.keras`) a un
sistema de dos modelos más una capa de reglas. El porqué está en
[reporte-arquitectura-modelo.pdf](../reporte-arquitectura-modelo.pdf); este documento es el plan de
trabajo.

## Cuántos modelos y qué hace cada uno

Son **dos modelos de IA** y **una capa de reglas** (que no es un modelo, es código).

| | Modelo 1 · Detector de objetos | Modelo 2 · Clasificador de escena | Capa 3 · Reglas |
|---|---|---|---|
| Qué responde | *Qué objeto hay y dónde* | *Qué está pasando en la imagen* | *¿Es una amenaza? ¿Cuál?* |
| Salida | Cajas con clase y confianza | Una probabilidad por etiqueta (varias pueden ser verdad a la vez) | Amenaza a notificar |
| Arquitectura | YOLO11n (Ultralytics), 640 px | MobileNetV3-Large preentrenada, 224 px, salida sigmoide | `flasky/app/detection.py` |
| Datos | Cajas dibujadas en Roboflow | Carpetas por etiqueta (sin dibujar nada) | Ninguno |
| Reemplaza a | Nada: es nuevo | `Aria.keras` | Las reglas actuales |

### Modelo 1 · Detector de objetos

Solo detecta cosas que caben en una caja. Clases, en el orden de `Artificial_Intelligence/detector/data.yaml`:

| Índice | Clase | Qué se encierra |
|---|---|---|
| 0 | `arma_blanca` | cuchillo, machete, navaja |
| 1 | `arma_corta` | pistola, revólver |
| 2 | `arma_larga` | rifle, escopeta |
| 3 | `fuego` | llamas visibles |
| 4 | `humo` | columna de humo, haya llama o no |
| 5 | `persona` | cada persona completa, en todas las imágenes |
| 6 | `persona_en_suelo` | persona tirada o caída |
| 7 | `perro` | perro, esté atacando o no |
| 8 | `vehiculo_danado` | coche o moto chocado |

No se etiquetan como caja: golpe, patada, forcejeo, pose amenazante ni encañonamiento. Son acciones o
relaciones entre objetos, y las resuelve el modelo 2 o la capa de reglas.

### Modelo 2 · Clasificador de escena

Multietiqueta: cada imagen puede llevar varias etiquetas (por ejemplo `pelea` y `arma`). Las carpetas
del dataset limpio se traducen así:

| Etiqueta | Carpetas de origen |
|---|---|
| `arma` | Arma blanca, Arma corta, Arma larga, Encañonamiento |
| `ataque_perro` | Ataque de perro |
| `choque` | Choques |
| `pelea` | Forcejeos, Golpe, Patada |
| `pose_amenazante` | Poses amenazantes |
| `incendio` | Incendio |
| `persona_herida` | Persona herida |
| `normalidad` | Normalidad |

`arma` se incluye aunque el detector ya cubra armas: da una segunda opinión barata, y las reglas pueden
exigir que los dos coincidan antes de avisar.

### Capa 3 · Reglas

Combina las dos salidas y el tiempo, como hoy hace `detection.py` con las detecciones repetidas:

| Amenaza | Condición propuesta |
|---|---|
| Armas de fuego | caja `arma_corta` o `arma_larga` con confianza ≥ 0.5 en N cuadros seguidos |
| Encañonamiento | caja de arma de fuego y caja `persona` que se tocan o están muy cerca |
| Armas blancas | caja `arma_blanca` en N cuadros |
| Incendio | caja `fuego` **o** (`humo` + escena `incendio`) |
| Persona herida | caja `persona_en_suelo` + escena `persona_herida` |
| Ataque de perro | caja `perro` + caja `persona` + escena `ataque_perro` |
| Choque | caja `vehiculo_danado` + escena `choque` |
| Pelea | escena `pelea` o `pose_amenazante` con ≥ 2 cajas `persona` |

Los umbrales y el número de cuadros se calibran con la carpeta `prueba-final`.

## Carpetas

El dataset definitivo es `AlertIA-dataset/` (fuera de git): una carpeta por clase, ya sin duplicados ni la persona que pidió no salir, y la carpeta `Detectores de objetos/` con las 2 700 imágenes sueltas que se etiquetan con cajas. `Artificial_Intelligence/scripts/split_models.py` lo reparte en `AlertIA-modelos/` cuando toca entrenar. El reparto es determinista: correrlo de nuevo da el
mismo resultado.

```
AlertIA-modelos/
├── reparto.json                 # conteos del reparto
├── prueba-final/<clase>/        # 10 % de cada clase. NINGÚN modelo la ve. Prueba del sistema completo.
├── escena/                      # Modelo 2
│   ├── train/<etiqueta>/        # 80 % de lo restante
│   └── val/<etiqueta>/          # 20 % de lo restante
└── detector/                    # Modelo 1
    ├── ronda-1/<clase>/         # hasta 300 imágenes por clase: lo primero que se sube a Roboflow
    ├── ronda-2/<clase>/         # el resto, para una segunda ronda si hace falta
    └── exportado/               # lo que Roboflow exporta en formato YOLOv11 (train/valid/test)
```

Reparto de referencia (antes de retirar a la persona; se recalcula al correr el script):

| Clase | Escena | Prueba final | Train | Val | Ronda 1 | Ronda 2 |
|---|---|---|---|---|---|---|
| Arma blanca | arma | 50 | 276 | 69 | 300 | 45 |
| Arma corta | arma | 37 | 261 | 57 | 300 | 18 |
| Arma larga | arma | 33 | 253 | 58 | 300 | 11 |
| Encañonamiento | arma | 50 | 318 | 60 | 300 | 78 |
| Ataque de perro | ataque_perro | 38 | 253 | 64 | 300 | 17 |
| Choques | choque | 80 | 592 | 164 | 300 | 456 |
| Forcejeos | pelea | 38 | 276 | 78 | | |
| Golpe | pelea | 50 | 263 | 63 | | |
| Patada | pelea | 50 | 265 | 61 | | |
| Poses amenazantes | pose_amenazante | 21 | 210 | 37 | | |
| Incendio | incendio | 150 | 1 061 | 250 | 300 | 1 011 |
| Persona herida | persona_herida | 66 | 489 | 101 | 300 | 290 |
| Normalidad | normalidad | 78 | 475 | 139 | 300 | 314 |
| **Total** | | **741** | **4 992** | **1 201** | **2 700** | **2 240** |

## Qué valida cada modelo y con qué

| Modelo | Valida con | Métrica que importa | Mínimo aceptable |
|---|---|---|---|
| Detector | `valid/` que exporta Roboflow (lo parte de la ronda 1) | mAP50 por clase; recall en armas | mAP50 ≥ 0.6 en armas y fuego |
| Escena | `escena/val/` | F1 por etiqueta (no exactitud: hay desbalance) | F1 ≥ 0.8 en incendio y pelea; ≥ 0.7 en el resto |
| Sistema completo | `prueba-final/` | Por amenaza: alertas correctas, alertas falsas en `Normalidad`, amenazas que no avisó | 0 falsas alarmas en Normalidad con los umbrales elegidos |

Regla de oro: `prueba-final/` no se sube a Roboflow ni se usa para entrenar ni para elegir umbrales a
ojo. Se mira una vez, al final, con el sistema armado.

## Pasos

1. **Etiquetar el detector en Roboflow.** Proyecto privado, tipo *Object Detection*, con las nueve
   clases de `data.yaml` en ese orden. Subir `detector/ronda-1/` completa (2 700 imágenes). Dejar que
   Roboflow parta 80/20 entre train y valid. Exportar en formato *YOLOv11* a `detector/exportado/`.
   - Encerrar el arma completa aunque la mano la tape en parte.
   - Marcar `persona` en todas las imágenes, incluidas las de Normalidad.
   - Marcar `vehiculo_danado` solo si hay daño visible; un coche sano no lleva caja.
2. **Entrenar el detector.** `yolo detect train data=Artificial_Intelligence/detector/data.yaml model=yolo11n.pt imgsz=640 epochs=60`.
   Si el mAP de armas no alcanza, pasar a `yolo11s.pt` o etiquetar la ronda 2.
3. **Entrenar el clasificador de escena** con `escena/train` y `escena/val` (script pendiente:
   `train_scene.py`, MobileNetV3-Large, pesos por clase, salida sigmoide).
4. **Escribir las reglas** nuevas en `detection.py`, con pruebas en `flasky/tests/`.
5. **Prueba final** con `prueba-final/` y anotar los resultados aquí.

## Bitácora

| Fecha | Qué se hizo |
|---|---|
| 2026-11-10 | Rama `AI-develope`. Plan de dos modelos. `split_models.py` y reparto en `AlertIA-modelos/`. `detector/data.yaml` con las nueve clases. |
| 2026-11-12 | Se retiraron 153 imágenes (y sus copias) de una persona que pidió no aparecer; se detectó con reconocimiento facial más revisión manual. Dataset definitivo consolidado en `AlertIA-dataset/` con `Detectores de objetos/` (2 700 imágenes sueltas). ZIP de Kaggle regenerado. |
