import threading
import time
import os
import serial
import serial.tools.list_ports
import signal
import sys

PIPE_PATH       = "/tmp/error_tracking"
WATER_PIPE_PATH = "/tmp/water_alert"
RED_PIPE_PATH   = "/tmp/red_tracking"

SIN_ESP32       = "--sin-esp32" in sys.argv
BAUD_RATE       = 115200
ESP32_USB_VIDS  = {0x10C4, 0x1A86, 0x0403, 0x303A}
ESP32_BOOT_TIME = 3.0

CANS_PER_DEPOSIT = 3

S_TRAMO_RECTO = 1.8
S_TRAMO_CURVA = 1.5

MIN_CENTERED_FRAMES    = 4
MAX_N_TOLERANCE        = 10
REACHED_CAN_PAUSE_TIME = 2.0

RED_PULSO_GIRO  = 0.3
RED_PULSO_PAUSA = 0.3
RED_GIRO_MAX    = 12.0
RED_AVANCE_TIME = 1.5
RED_CLOSE_WIDTH = 100
SIGNO_TRASERA   = 1.0

DEPOSIT_BACKUP_TIME = 1.0
DEPOSIT_OPEN_TIME   = 2.0

ERROR_THRESHOLD = 0.25
Kp              = 24.0
Kd              = 5.0

STUCK_TIME    = 6.0
STUCK_BACKUP  = 1.5
STUCK_FORWARD = 1.0

WATER_STOP_TIME     = 0.4
WATER_MIN_BACK      = 1.5
WATER_AVOID_TIMEOUT = 8.0
WATER_STUCK_TIME    = 3.0
WATER_EXTRA_BACK    = 2.0
WATER_TURN_TIME     = 2.5

ESTADOS_INTERRUMPIBLES = {
    "SEARCHING",
    "APPROACHING",
    "WATER_CLEAR_BACK",
}

USAR_ULTRASONICOS  = False
OBSTACLE_BACK_TIME = 2.0
ESTADOS_OBSTACULO  = {"SEARCHING", "APPROACHING", "SEARCHING_RED"}


class KalmanFilter1D:
    def __init__(self, q=0.01, r=0.10):
        self.q = q; self.r = r
        self.x = 0.0; self.p = 1.0

    def update(self, z):
        self.p += self.q
        k       = self.p / (self.p + self.r)
        self.x += k * (z - self.x)
        self.p *= (1.0 - k)
        return self.x

    def reset(self):
        self.x = 0.0; self.p = 1.0


class StuckDetector:
    ESTADOS_ACTIVOS = ("SEARCHING", "APPROACHING", "SEARCHING_RED", "APPROACHING_RED")

    def __init__(self):
        self.reset()

    def reset(self):
        self.last_cmd       = None
        self.same_cmd_since = time.time()
        self.unsticking     = False
        self.unstick_start  = None
        self.unstick_fase   = None

    def update(self, cmd_actual, estado):
        if estado not in self.ESTADOS_ACTIVOS:
            self.reset()
            return False
        if cmd_actual != self.last_cmd:
            self.last_cmd       = cmd_actual
            self.same_cmd_since = time.time()
        if time.time() - self.same_cmd_since >= STUCK_TIME:
            if not self.unsticking:
                self.unsticking    = True
                self.unstick_start = time.time()
                self.unstick_fase  = "BACK"
                log("Stuck detected — starting recovery")
            return True
        return False

    def execute(self):
        t = time.time() - self.unstick_start
        if self.unstick_fase == "BACK":
            ciclo = int(t / 0.2) % 2
            enviar("B" if ciclo == 0 else "F")
            if t >= 1.2:
                self.unstick_fase  = "ESCAPE"
                self.unstick_start = time.time()
        elif self.unstick_fase == "ESCAPE":
            enviar("CR")
            if t >= STUCK_FORWARD:
                self.reset()
                return False
        return True


print_lock = threading.Lock()
running    = True
ultras     = None

def log(msg):
    with print_lock:
        print(f"[{time.strftime('%H:%M:%S')}] {msg}")


class Canal:
    def __init__(self, path, nombre, max_edad=0.5):
        self.path     = path
        self.nombre   = nombre
        self.max_edad = max_edad
        self.lock     = threading.Lock()
        self.dato     = None
        self.t_dato   = 0.0

    def hilo(self):
        global running
        log(f"Waiting for {self.nombre} pipe...")
        while running and not os.path.exists(self.path):
            time.sleep(0.5)
        with open(self.path, "r") as pipe:
            log(f"{self.nombre} pipe connected.")
            while running:
                linea = pipe.readline()
                if not linea:
                    log(f"{self.nombre} pipe closed.")
                    running = False
                    break
                linea = linea.strip()
                if linea:
                    with self.lock:
                        self.dato   = linea
                        self.t_dato = time.time()

    def leer(self):
        with self.lock:
            if self.dato is None:
                return "N"
            if self.max_edad is not None and time.time() - self.t_dato > self.max_edad:
                return "N"
            return self.dato

    def listo(self):
        with self.lock:
            return self.dato is not None


frontal = Canal(PIPE_PATH,       "front camera")
trasera = Canal(RED_PIPE_PATH,   "rear camera")
agua    = Canal(WATER_PIPE_PATH, "water", max_edad=None)


def leer_agua():
    dato = agua.leer()
    if dato.startswith("W"):
        partes = dato.split(":")
        return True, (partes[1] if len(partes) > 1 else "C")
    return False, "C"


def parsear_dato(dato):
    if dato is None or dato == "N":
        return {"tipo": "N", "error": 0.0, "ancho": 0}
    partes = dato.split(":")
    if len(partes) >= 2 and partes[0] in ("CAN", "RED"):
        try:
            ancho = int(partes[2]) if len(partes) >= 3 else 0
            return {"tipo": partes[0], "error": float(partes[1]), "ancho": ancho}
        except ValueError:
            pass
    return {"tipo": "N", "error": 0.0, "ancho": 0}


ser_lock = threading.RLock()
ser_obj  = None

def buscar_puerto_esp32():
    puertos_usb = [p for p in serial.tools.list_ports.comports()
                   if p.vid is not None and ("ttyUSB" in p.device or "ttyACM" in p.device)]
    for p in puertos_usb:
        if p.vid in ESP32_USB_VIDS:
            return p.device
    return puertos_usb[0].device if puertos_usb else None

def esperar_arranque_esp32(s):
    limite = time.time() + ESP32_BOOT_TIME
    while time.time() < limite:
        linea = s.readline().decode(errors="ignore").strip()
        if "listo" in linea:
            break
    s.reset_input_buffer()

def abrir_serial():
    while running:
        puerto = buscar_puerto_esp32()
        if puerto:
            try:
                s = serial.Serial(puerto, BAUD_RATE, timeout=0.2)
                esperar_arranque_esp32(s)
                log(f"ESP32 connected on {puerto}")
                return s
            except (serial.SerialException, OSError) as e:
                log(f"Could not open {puerto}: {e}")
        else:
            log("ESP32 not found on micro-USB, retrying in 2s...")
        time.sleep(2)
    return None

def conectar_serial():
    global ser_obj
    if SIN_ESP32:
        log("Running WITHOUT ESP32 — commands are only printed")
        return
    ser_obj = abrir_serial()

def cerrar_serial():
    with ser_lock:
        try:
            if ser_obj:
                ser_obj.close()
        except Exception:
            pass

def hilo_watchdog_serial():
    global ser_obj
    while running:
        time.sleep(1.0)
        with ser_lock:
            caido = ser_obj is None or not ser_obj.is_open
        if not caido:
            continue
        log("Serial dropped — reconnecting...")
        nuevo = abrir_serial()
        if nuevo is None:
            break
        with ser_lock:
            ser_obj = nuevo
        enviar("M")

def hilo_lectura_esp32():
    while running:
        with ser_lock:
            s = ser_obj
        if s is None or not s.is_open:
            time.sleep(0.2)
            continue
        try:
            s.readline()
        except Exception:
            try:
                s.close()
            except Exception:
                pass
            time.sleep(0.2)

ultimo_impreso = {"tipo": None, "t": 0.0}

def imprimir_comando(cmd):
    cmd   = str(cmd)
    tipo  = "BP" if cmd.startswith("BP:") else ("PD" if cmd[:1].isdigit() or cmd[:1] == "-" else cmd)
    ahora = time.time()
    if tipo != ultimo_impreso["tipo"] or (tipo in ("PD", "BP") and ahora - ultimo_impreso["t"] >= 0.5):
        log(f"[ESP32] ← {cmd}")
        ultimo_impreso["tipo"] = tipo
        ultimo_impreso["t"]    = ahora

def enviar(cmd):
    if SIN_ESP32:
        imprimir_comando(cmd)
        return
    with ser_lock:
        if ser_obj is None or not ser_obj.is_open:
            return
        try:
            ser_obj.write((str(cmd) + "\n").encode())
        except (serial.SerialException, OSError):
            log(f"Send error '{cmd}' — watchdog will reconnect")
            cerrar_serial()


class PatronS:
    def __init__(self):
        self.reset()

    def reset(self):
        self.fase       = "RECTO"
        self.direccion  = "DER"
        self.fase_start = time.time()

    def update(self):
        elapsed = time.time() - self.fase_start
        if self.fase == "RECTO":
            enviar("F")
            if elapsed >= S_TRAMO_RECTO:
                self.fase       = "CURVA"
                self.fase_start = time.time()
        elif self.fase == "CURVA":
            enviar("CR" if self.direccion == "DER" else "CL")
            if elapsed >= S_TRAMO_CURVA:
                self.direccion  = "IZQ" if self.direccion == "DER" else "DER"
                self.fase       = "RECTO"
                self.fase_start = time.time()


class BusquedaRojo:
    def __init__(self):
        self.reset()

    def reset(self):
        self.fase       = "GIRO"
        self.fase_start = time.time()

    def avanzando(self):
        return self.fase == "AVANCE"

    def update(self):
        t = time.time() - self.fase_start
        if self.fase == "GIRO":
            if t >= RED_GIRO_MAX:
                self.fase       = "AVANCE"
                self.fase_start = time.time()
                cmd = "F"
            else:
                ciclo = t % (RED_PULSO_GIRO + RED_PULSO_PAUSA)
                cmd = "R" if ciclo < RED_PULSO_GIRO else "S"
        else:
            if t >= RED_AVANCE_TIME:
                self.fase       = "GIRO"
                self.fase_start = time.time()
                cmd = "S"
            else:
                cmd = "F"
        enviar(cmd)
        return cmd


def maquina_de_estados():
    global running

    estado       = "SEARCHING"
    estado_start = time.time()

    cans_collected      = 0
    cans_total          = 0
    centered_count      = 0
    frames_perdidos     = 0
    ultimo_comando      = 0.0
    deposito_abierto    = False
    water_lado_guardado = "C"

    kalman_can = KalmanFilter1D()
    kalman_red = KalmanFilter1D()

    prev_error_can = 0.0
    prev_error_red = 0.0
    last_tick      = time.time()

    patron_s      = PatronS()
    busqueda_rojo = BusquedaRojo()
    stuck         = StuckDetector()

    def cambiar_estado(nuevo, razon=""):
        nonlocal estado, estado_start, centered_count, frames_perdidos
        nonlocal prev_error_can, prev_error_red, ultimo_comando, deposito_abierto
        log(f"{estado} → {nuevo}  ({razon})")
        estado           = nuevo
        estado_start     = time.time()
        centered_count   = 0
        frames_perdidos  = 0
        ultimo_comando   = 0.0
        deposito_abierto = False
        prev_error_can   = 0.0
        prev_error_red   = 0.0
        kalman_can.reset()
        kalman_red.reset()
        patron_s.reset()
        busqueda_rojo.reset()
        stuck.reset()

    def elapsed():
        return time.time() - estado_start

    def estado_busqueda():
        return "SEARCHING_RED" if cans_collected >= CANS_PER_DEPOSIT else "SEARCHING"

    enviar("S")
    enviar("M")
    log(f"Starting SEARCHING — {CANS_PER_DEPOSIT} cans per deposit cycle")

    while running:
        now       = time.time()
        dt        = now - last_tick
        last_tick = now

        dato      = parsear_dato(frontal.leer())
        dato_rojo = parsear_dato(trasera.leer())
        agua_activa, lado_agua = leer_agua()
        obstaculo = ultras.obstaculo() if ultras else None

        interrumpible =(estado in ESTADOS_INTERRUMPIBLES or
                         (estado == "SEARCHING_RED" and busqueda_rojo.avanzando()))

        if agua_activa and interrumpible:
            enviar("S")
            log(f"[WATER] Detected at {lado_agua} during {estado} → evading")
            cambiar_estado("AVOIDING_WATER", f"Water at {lado_agua}")
            time.sleep(0.05)
            continue

        elif obstaculo is not None and estado in ESTADOS_OBSTACULO:
            sensor, distancia = obstaculo
            enviar("S")
            log(f"[ULTRA] Sensor {sensor} at {distancia:.0f} cm during {estado} → backing up")
            cambiar_estado("AVOIDING_OBSTACLE", f"Sensor {sensor}")

        elif stuck.update(ultimo_comando, estado):
            if stuck.execute():
                time.sleep(0.08)
                continue
            else:
                log("Recovery done — resuming")
                stuck.reset()
                patron_s.reset()
                busqueda_rojo.reset()

        elif estado == "SEARCHING":
            patron_s.update()
            ultimo_comando = "S_PATRON"
            if dato["tipo"] == "CAN":
                enviar("J")
                cambiar_estado("APPROACHING", "Can detected")

        elif estado == "APPROACHING":
            if dato["tipo"] == "CAN":
                frames_perdidos = 0
                error_k = kalman_can.update(dato["error"])
                d_error = (error_k - prev_error_can) / max(dt, 0.001)
                corr    = (Kp * error_k) + (Kd * d_error)
                prev_error_can = error_k
                ultimo_comando = corr
                enviar(round(corr, 2))
                if abs(error_k) < ERROR_THRESHOLD:
                    centered_count += 1
                else:
                    centered_count = max(0, centered_count - 1)
            else:
                frames_perdidos += 1
                if frames_perdidos < MAX_N_TOLERANCE:
                    enviar(round(ultimo_comando, 2))
                else:
                    if centered_count >= MIN_CENTERED_FRAMES:
                        cans_collected += 1
                        cans_total     += 1
                        enviar("S")
                        log(f"✓ CAN COLLECTED — Pausing {REACHED_CAN_PAUSE_TIME}s")
                        cambiar_estado("REACHED_CAN", f"Can {cans_collected}/{CANS_PER_DEPOSIT}")
                    else:
                        enviar("M")
                        cambiar_estado("SEARCHING", "Can missed")

        elif estado == "REACHED_CAN":
            enviar("S")
            if elapsed() >= REACHED_CAN_PAUSE_TIME:
                enviar("M")
                if cans_collected >= CANS_PER_DEPOSIT:
                    cambiar_estado("SEARCHING_RED",
                                   f"{cans_collected} cans, seeking bin with rear camera")
                else:
                    cambiar_estado("SEARCHING", "Seeking next can")

        elif estado == "SEARCHING_RED":
            if dato_rojo["tipo"] == "RED":
                enviar("S")
                cambiar_estado("APPROACHING_RED", "Red bin detected by rear camera")
            else:
                ultimo_comando = busqueda_rojo.update()

        elif estado == "APPROACHING_RED":
            if dato_rojo["tipo"] == "RED":
                frames_perdidos = 0
                error_k = kalman_red.update(SIGNO_TRASERA * dato_rojo["error"])
                d_error = (error_k - prev_error_red) / max(dt, 0.001)
                corr    = (Kp * error_k) + (Kd * d_error)
                prev_error_red = error_k
                ultimo_comando = corr
                enviar(f"BP:{corr:.2f}")
                log(f"RED width={dato_rojo['ancho']}px  error={error_k:.3f}")
                if dato_rojo["ancho"] >= RED_CLOSE_WIDTH:
                    enviar("S")
                    cambiar_estado("DEPOSITING",
                                   f"Bin at {dato_rojo['ancho']}px behind — depositing")
            else:
                frames_perdidos += 1
                if frames_perdidos < MAX_N_TOLERANCE:
                    enviar(f"BP:{ultimo_comando:.2f}")
                else:
                    enviar("S")
                    cambiar_estado("SEARCHING_RED", "Bin lost, retrying")

        elif estado == "DEPOSITING":
            t = elapsed()
            if t < DEPOSIT_BACKUP_TIME:
                enviar("BL")
            elif t < DEPOSIT_BACKUP_TIME + DEPOSIT_OPEN_TIME:
                if not deposito_abierto:
                    enviar("DO")
                    deposito_abierto = True
                enviar("BL")
            else:
                enviar("DC")
                enviar("S")
                enviar("M")
                cans_collected = 0
                log(f"Deposit complete — total={cans_total}")
                cambiar_estado("SEARCHING", "Deposit done, continuing")

        elif estado == "AVOIDING_WATER":
            agua_ahora, lado_ahora = leer_agua()
            t_ev = elapsed()

            if t_ev >= WATER_AVOID_TIMEOUT:
                enviar("S")
                log("Water avoidance timeout — resuming")
                cambiar_estado(estado_busqueda(), "Water timeout")

            elif not agua_ahora and t_ev >= WATER_MIN_BACK:
                enviar("S")
                log("Water cleared — starting extra reverse")
                water_lado_guardado = lado_ahora
                cambiar_estado("WATER_CLEAR_BACK", f"Side={lado_ahora}")

            elif t_ev < WATER_STOP_TIME:
                enviar("S")

            elif t_ev > WATER_STOP_TIME + WATER_STUCK_TIME:
                ciclo = int((t_ev - WATER_STOP_TIME) / 1.0) % 2
                if ciclo == 0:
                    enviar("BK")
                    log("⚠ Stuck in water — rocking BK")
                else:
                    enviar("BA")
                    log("⚠ Stuck in water — rocking BA")

            else:
                if lado_ahora == "L":
                    enviar("BK")
                elif lado_ahora == "R":
                    enviar("BA")
                else:
                    enviar("BK")

        elif estado == "AVOIDING_OBSTACLE":
            if elapsed() < OBSTACLE_BACK_TIME:
                enviar("BA")
            else:
                enviar("S")
                cambiar_estado(estado_busqueda(), "Obstacle avoided")

        elif estado == "WATER_CLEAR_BACK":
            t_ev = elapsed()

            if t_ev < WATER_EXTRA_BACK:
                if water_lado_guardado == "R":
                    enviar("BA")
                else:
                    enviar("BK")

            elif t_ev < WATER_EXTRA_BACK + WATER_TURN_TIME:
                if water_lado_guardado == "R":
                    enviar("CL")
                else:
                    enviar("CR")

            else:
                enviar("S")
                log("Evasion complete — resuming")
                cambiar_estado(estado_busqueda(), "Water avoided")

        time.sleep(0.08)

    log("FSM stopped.")


def apagado_limpio(signum=None, frame=None):
    global running
    log("Clean shutdown — stopping ESP32...")
    running = False
    for _ in range(3):
        enviar("S")
        enviar("M")
        time.sleep(0.05)
    cerrar_serial()
    if ultras:
        ultras.cerrar()
    log("ESP32 stopped. Done.")
    sys.exit(0)


def iniciar_ultrasonicos():
    global ultras
    try:
        from ultrasonicos import Ultrasonicos
        ultras = Ultrasonicos()
        log("Ultrasonic sensors running.")
    except Exception as e:
        ultras = None
        log(f"⚠ Ultrasonic sensors unavailable ({e}) — continuing without them")


def main():
    signal.signal(signal.SIGINT,  apagado_limpio)
    signal.signal(signal.SIGTERM, apagado_limpio)

    conectar_serial()

    if USAR_ULTRASONICOS:
        iniciar_ultrasonicos()

    hilos = [frontal.hilo, trasera.hilo, agua.hilo]
    if not SIN_ESP32:
        hilos += [hilo_watchdog_serial, hilo_lectura_esp32]
    for objetivo in hilos:
        threading.Thread(target=objetivo, daemon=True).start()

    log("Waiting for camera calibration to finish...")
    while running and not (frontal.listo() and trasera.listo()):
        time.sleep(0.1)

    maquina_de_estados()
    apagado_limpio()

if __name__ == "__main__":
    main()
