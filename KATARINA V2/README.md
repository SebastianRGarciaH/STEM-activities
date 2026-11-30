# Katarina — Robot Limpiador de Playa 🏖️🤖

**BeachBot · Torneo Mexicano de Robótica (TMR) — categoría Limpiador de Playa**

![Raspberry Pi 4](https://img.shields.io/badge/Raspberry%20Pi%204-A22846?logo=raspberrypi&logoColor=white)
![ESP32](https://img.shields.io/badge/ESP32-E7352C?logo=espressif&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![OpenCV](https://img.shields.io/badge/OpenCV-5C3EE8?logo=opencv&logoColor=white)

Katarina es un robot autónomo que recorre una franja de playa, detecta y recoge latas negras con visión por computadora, evita el agua y los obstáculos, y deposita las latas en un bote rojo, todo sin intervención humana.

Esta versión agrega una **segunda cámara** (trasera) para encontrar el bote y **cuatro sensores ultrasónicos** para esquivar obstáculos.

![Katarina](evidencia/katarina.jpg)

---

## Qué hace

1. **Busca latas** con la cámara frontal haciendo un barrido en S sobre la arena.
2. **Se acerca y recoge** cada lata con una banda transportadora, corrigiendo la dirección con un control PD.
3. **Cada 3 latas** cambia a la cámara trasera, gira a pulsos hasta encontrar el bote rojo y **retrocede hacia él** para depositar.
4. **Abre la compuerta**, vacía las latas y vuelve a buscar.
5. En cualquier momento, si detecta **agua** o un **obstáculo**, interrumpe la tarea, lo esquiva y regresa a lo que estaba haciendo.

## Arquitectura

```mermaid
flowchart LR
    CF[Cámara frontal] --> V[vision.py]
    CT[Cámara trasera] --> V
    V -->|FIFO| M[master.py<br/>máquina de estados]
    U[4× HC-SR04] --> UL[ultrasonicos.py]
    UL --> M
    M -->|serial USB| E[ESP32]
    E --> MOT[Motores]
    E --> BT[Banda transportadora]
    E --> CP[Compuerta]
```

| Componente | Función |
|---|---|
| **Raspberry Pi 4** | Visión, máquina de estados y lectura de ultrasónicos (Python) |
| **ESP32** | Controlador de motores, banda y compuerta; recibe comandos por serial USB |
| **Cámara frontal** (640×480) | Detecta latas negras y agua |
| **Cámara trasera** (640×480) | Detecta el bote rojo para el depósito en reversa |
| **4 sensores HC-SR04** | Detectan obstáculos a menos de 25 cm |
| **Named pipes (FIFO)** | Comunicación entre `vision.py` y `master.py` |

La Raspberry y el ESP32 se comunican **solo por el cable micro-USB**, sin usar los pines GPIO para serial.

## Máquina de estados

```mermaid
stateDiagram-v2
    [*] --> SEARCHING
    SEARCHING --> APPROACHING: lata detectada
    APPROACHING --> REACHED_CAN: lata recogida
    APPROACHING --> SEARCHING: lata perdida
    REACHED_CAN --> SEARCHING: menos de 3 latas
    REACHED_CAN --> SEARCHING_RED: 3 latas
    SEARCHING_RED --> APPROACHING_RED: bote rojo en cámara trasera
    APPROACHING_RED --> SEARCHING_RED: bote perdido
    APPROACHING_RED --> DEPOSITING: bote alcanzado
    DEPOSITING --> SEARCHING
```

**Interrupciones**, que pueden ocurrir durante la búsqueda o el acercamiento:

| Evento | Estado | Respuesta |
|---|---|---|
| Agua (≥15% de la imagen en azul) | `AVOIDING_WATER` → `WATER_CLEAR_BACK` | Reversa curva hacia el lado contrario al agua |
| Obstáculo (< 25 cm) | `AVOIDING_OBSTACLE` | Retrocede 2 s hacia atrás-izquierda |

Al terminar, el robot regresa a la búsqueda que tenía activa (latas o bote). Los ultrasónicos se ignoran mientras retrocede hacia el bote, mientras deposita y mientras esquiva agua, para que el bote no cuente como obstáculo.

## Técnicas principales

- **Detección de latas**: máscara HSV + filtros de forma (relación de aspecto, solidez, circularidad, convexidad) para descartar sombras y piedras.
- **Autocalibración de brillo**: al arrancar calcula el umbral a partir de la luminancia mediana del cuadro, para adaptarse a la luz del lugar.
- **Filtro de Kalman 1D**: suaviza el error lateral antes del control y elimina comandos temblorosos.
- **Control PD**: hacia adelante para las latas y en reversa (`BP:`) para el bote, usando la cámara trasera (`Kp = 24`, `Kd = 5`).
- **Seguimiento por centroide**: mantiene la misma lata entre cuadros para no cambiar de objetivo a medio camino.
- **Detección del lado del agua**: el centroide del contorno azul más grande decide hacia dónde hacer la reversa.
- **Búsqueda del bote a pulsos**: gira en pulsos cortos para que la cámara trasera lo encuentre; si da la vuelta completa sin verlo, avanza y vuelve a intentar.
- **Lectura de ultrasónicos**: lee los 4 sensores uno por uno para que no se interfieran y toma la mediana de 3 lecturas. Usa `lgpio`, que registra el tiempo de cada eco en el kernel, así no pierde precisión aunque las cámaras ocupen el CPU.
- **Detector de atasco**: si lleva 6 s con el mismo comando, ejecuta una rutina de reversa y giro para salir de la arena suelta.
- **Watchdog serial**: detecta solo el puerto USB del ESP32 y se reconecta si el cable se mueve.

## Conexión de los ultrasónicos

Pines de la Raspberry Pi 4 (numeración GPIO BCM; el pin físico va entre paréntesis):

| Sensor | TRIG | ECHO |
|---|---|---|
| 0 | GPIO 5 (pin 29) | GPIO 17 (pin 11) |
| 1 | GPIO 6 (pin 31) | GPIO 27 (pin 13) |
| 2 | GPIO 13 (pin 33) | GPIO 22 (pin 15) |
| 3 | GPIO 19 (pin 35) | GPIO 26 (pin 37) |

- **Alimentación:** VCC a 5 V (pin 2 o 4) y GND a cualquier tierra.
- **Divisor de voltaje en cada ECHO:** 1 kΩ entre ECHO y el GPIO, y 2 kΩ entre el GPIO y GND. El HC-SR04 manda 5 V y la Raspberry solo tolera 3.3 V.
- Los sensores van montados a unos 15 cm o más de altura, por encima de las latas, para que no las confundan con obstáculos.

## Comandos seriales (Raspberry → ESP32)

| Comando | Acción |
|---|---|
| `F` / `B` | Adelante / atrás |
| `R` / `L` | Giro sobre su eje a la derecha / izquierda |
| `CR` / `CL` | Curva a la derecha / izquierda |
| `BK` / `BA` / `BL` | Reversa derecha / reversa izquierda / reversa lenta |
| `S` | Alto |
| `M` / `J` | Encender banda transportadora |
| `DO` / `DC` | Abrir / cerrar compuerta |
| `{float}` | Corrección PD hacia adelante |
| `BP:{float}` | Corrección PD en reversa (cámara trasera) |

## Uso

**Dependencias** (en Raspberry Pi OS se instalan con `apt`, no con `pip`):

```bash
sudo apt install python3-opencv python3-numpy python3-serial python3-lgpio
```

**Ejecutar** (en dos terminales):

```bash
# Terminal 1 — visión
python3 vision.py

# Terminal 2 — máquina de estados
python3 master.py
```

`vision.py` se queda esperando hasta que `master.py` abre el pipe; es el comportamiento normal de los FIFO. Si corres por SSH, pon `SHOW_DEBUG = False` en `vision.py`.

**Modo de prueba sin ESP32:**

```bash
python3 master.py --sin-esp32
```

Corre la visión, la máquina de estados y los ultrasónicos, pero imprime en la terminal los comandos en vez de mandarlos a los motores.

## Calibración (opcional)

El código funciona con sus valores por defecto. `calibrar.py` sirve para ajustarlos en la arena si algo no sale bien. Antes de usarlo, detén `vision.py` y `master.py`.

| Comando | Para qué sirve | Necesita ESP32 |
|---|---|---|
| `python3 calibrar.py camaras` | Identifica cuál cámara es la frontal y cuál la trasera | No |
| `python3 calibrar.py rojo` | Mide el ancho del bote en píxeles para `RED_CLOSE_WIDTH` | No |
| `python3 calibrar.py giro` | Mide el tiempo de una vuelta completa para `RED_GIRO_MAX` | Sí |
| `python3 calibrar.py reversa` | Verifica si `SIGNO_TRASERA` debe cambiar a `-1` | Sí |
| `python3 calibrar.py ultras` | Muestra en vivo la distancia de cada sensor | No |

## Parámetros ajustables

| Parámetro | Archivo | Descripción |
|---|---|---|
| `CAM_FRONTAL` / `CAM_TRASERA` | `vision.py` | Ruta de cada cámara |
| `DANGER_ON` / `DANGER_OFF` | `vision.py` | Umbrales de proporción de azul para detectar agua |
| `CANS_PER_DEPOSIT` | `master.py` | Latas antes de ir al bote (3) |
| `Kp`, `Kd` | `master.py` | Ganancias del control PD |
| `RED_CLOSE_WIDTH` | `master.py` | Ancho del bote (px) a partir del cual deposita |
| `SIGNO_TRASERA` | `master.py` | `1` o `-1` según cómo esté montada la cámara trasera |
| `STUCK_TIME` | `master.py` | Segundos con el mismo comando antes de la rutina de atasco |
| `USAR_ULTRASONICOS` | `master.py` | Activa o desactiva los sensores |
| `DIST_OBSTACULO_CM` | `ultrasonicos.py` | Distancia de detección (25 cm por defecto) |

## Estado

- [x] Segunda cámara (trasera) para localizar el bote
- [x] Ciclo de depósito en reversa cada 3 latas
- [x] 4 sensores ultrasónicos con estado de evasión
- [x] Comunicación serial solo por USB
- [x] Script de calibración y modo de prueba sin ESP32
- [ ] Pruebas completas en arena
- [ ] Esquiva específica del maniquí
- [ ] Cámaras adicionales

## Estructura

```
├── README.md
├── codigo/
│   ├── vision.py         ← detección con ambas cámaras
│   ├── master.py         ← máquina de estados y control
│   ├── ultrasonicos.py   ← lectura de los 4 HC-SR04
│   ├── calibrar.py       ← calibración en campo
│   └── esp32             ← firmware del controlador de motores
└── evidencia/            ← fotos, videos y constancias
```

Repositorio del código: [SebastianRGarciaH/Beachbot](https://github.com/SebastianRGarciaH/Beachbot)

## Equipo

- **Sebastián René García Herrero** — líder del equipo, visión y programación · [@SebastianRGarciaH](https://github.com/SebastianRGarciaH)
<!-- Agrega aquí al resto del equipo -->
