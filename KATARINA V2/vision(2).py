import cv2
import numpy as np
import os
import errno
import time
import threading

SHOW_DEBUG = True

PIPE_PATH       = "/tmp/error_tracking"
WATER_PIPE_PATH = "/tmp/water_alert"
RED_PIPE_PATH   = "/tmp/red_tracking"

CAM_FRONTAL = "/dev/video0"
CAM_TRASERA = "/dev/video2"

RESOLUCION_W = 640
RESOLUCION_H = 480
FPS          = 20

MAX_DIST_CENTROID = 80
KERNEL            = np.ones((6, 6), np.uint8)

MIN_AREA_CAN = 800
MIN_AREA_RED = 1200

DANGER_ON  = 0.15
DANGER_OFF = 0.015

running      = True
frames_debug = {}
debug_lock   = threading.Lock()


def calibrar_umbral(cap, n_frames=10):
    print("[CALIB] Calibrating black threshold...")
    valores_v = []
    for _ in range(n_frames):
        ret, frame = cap.read()
        if not ret:
            continue
        h, w = frame.shape[:2]
        hsv     = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        v_ch    = hsv[h // 2:, :, 2].flatten()
        v_medio = v_ch[(v_ch > 30) & (v_ch < 250)]
        valores_v.extend(v_medio.tolist())
        time.sleep(0.05)

    if len(valores_v) < 100:
        return 0.65, 40, 160

    arr            = np.array(valores_v)
    brillo_fondo   = np.percentile(arr, 50)
    umbral_objetos = np.percentile(arr, 20)
    multiplier     = float(np.clip(umbral_objetos / max(1.0, brillo_fondo), 0.35, 0.80))
    min_thr        = int(np.clip(umbral_objetos * 0.70, 20, 60))
    max_thr        = int(np.clip(umbral_objetos * 1.30, 80, 200))
    return multiplier, min_thr, max_thr


def es_lata_valida(contorno, bbox, min_area=MIN_AREA_CAN):
    x, y, bw, bh  = bbox
    area_contorno = cv2.contourArea(contorno)

    if area_contorno < min_area: return False, "small_area"
    if area_contorno > 60000:    return False, "large_area"
    if bw < 25:                  return False, "narrow"

    aspect = bh / max(1, bw)
    if aspect < 0.50 or aspect > 3.5: return False, f"aspect={aspect:.2f}"

    solidez = area_contorno / max(1, bw * bh)
    if solidez < 0.45: return False, f"solidity={solidez:.2f}"

    perimetro = cv2.arcLength(contorno, True)
    if perimetro > 0:
        circularidad = (4 * np.pi * area_contorno) / (perimetro ** 2)
        if circularidad < 0.35: return False, f"circ={circularidad:.2f}"

    hull       = cv2.convexHull(contorno)
    convexidad = area_contorno / max(1, cv2.contourArea(hull))
    if convexidad < 0.80: return False, f"conv={convexidad:.2f}"

    return True, "ok"


def compute_error(cx, w):
    zone_l = 3 * (w // 8)
    zone_r = 5 * (w // 8)
    if cx < zone_l:   raw = (cx - zone_l) / zone_l
    elif cx > zone_r: raw = (cx - zone_r) / (w - zone_r)
    else:             raw = 0.0
    return float(np.clip(raw, -1.0, 1.0))


def limpiar_mascara(m):
    cv2.morphologyEx(m, cv2.MORPH_OPEN,  KERNEL, dst=m)
    cv2.morphologyEx(m, cv2.MORPH_CLOSE, KERNEL, dst=m)
    return m


class Pipe:
    def __init__(self, path):
        self.path = path
        self.fd   = None
        try:
            os.mkfifo(path)
        except OSError as e:
            if e.errno != errno.EEXIST:
                raise

    def conectar(self):
        self.fd = open(self.path, "w", buffering=1)
        print(f"[VISION] Pipe connected: {self.path}")

    def escribir(self, msg):
        try:
            self.fd.write(msg + "\n")
        except (BrokenPipeError, OSError):
            print(f"[VISION] Master disconnected from {self.path}. Reconnecting...")
            try:
                self.fd.close()
            except (BrokenPipeError, OSError):
                pass
            self.conectar()


def abrir_camara(dispositivo, nombre):
    while running:
        cap = cv2.VideoCapture(dispositivo, cv2.CAP_V4L2)
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH,  RESOLUCION_W)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, RESOLUCION_H)
        cap.set(cv2.CAP_PROP_FPS,          FPS)
        if cap.isOpened():
            print(f"[VISION] {nombre} camera opened ({dispositivo})")
            return cap
        cap.release()
        print(f"[VISION] {nombre} camera unavailable ({dispositivo}), retrying in 2s...")
        time.sleep(2)
    return None


def publicar_debug(nombre, img):
    if SHOW_DEBUG:
        with debug_lock:
            frames_debug[nombre] = img


class DetectorFrontal:
    def __init__(self, brightness_mult, min_thr, max_thr):
        self.brightness_mult = brightness_mult
        self.min_thr         = min_thr
        self.max_thr         = max_thr
        self.blue_warning    = False
        self.last_pos_black  = None

    def procesar(self, frame):
        h, w = frame.shape[:2]
        hsv  = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

        brillo = np.mean(hsv[h // 2:, :, 2])
        umbral = int(np.clip(brillo * self.brightness_mult, self.min_thr, self.max_thr))

        mask_black = limpiar_mascara(cv2.inRange(hsv, np.array([0,  0,  0 ]), np.array([180, 200, umbral])))
        mask_blue  = limpiar_mascara(cv2.inRange(hsv, np.array([75, 40, 80]), np.array([135, 255, 255])))

        mask_black[:int(h * 0.40), :] = 0

        ratio_agua = cv2.countNonZero(mask_blue) / max(1, mask_blue.size)

        if self.blue_warning and ratio_agua < DANGER_OFF:
            self.blue_warning = False
        elif not self.blue_warning and ratio_agua > DANGER_ON:
            self.blue_warning = True

        water_side = "C"
        if self.blue_warning:
            cnts_blue, _ = cv2.findContours(mask_blue, cv2.RETR_EXTERNAL,
                                            cv2.CHAIN_APPROX_SIMPLE)
            if cnts_blue:
                c_max = max(cnts_blue, key=cv2.contourArea)
                M_b   = cv2.moments(c_max)
                if M_b["m00"] > 0:
                    cx_w       = int(M_b["m10"] / M_b["m00"])
                    water_side = "L" if cx_w < w // 2 else "R"

        msg_agua = f"W:{water_side}" if self.blue_warning else "C"

        if self.blue_warning:
            self.last_pos_black = None
            if SHOW_DEBUG:
                cv2.rectangle(frame, (0, 0), (w, h), (255, 80, 0), 3)
                cv2.putText(frame, f"WATER:{water_side} ({ratio_agua*100:.1f}%)",
                            (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 80, 0), 2)
            return "N", msg_agua, mask_blue

        best_can = self._mejor_lata(mask_black)
        if best_can is None:
            return "N", msg_agua, mask_blue

        x, y, bw, bh        = cv2.boundingRect(best_can)
        cx_can              = x + bw // 2
        cy_can              = y + bh // 2
        self.last_pos_black = (cx_can, cy_can)
        error               = compute_error(cx_can, w)
        if SHOW_DEBUG:
            cv2.rectangle(frame, (x, y), (x + bw, y + bh), (0, 255, 0), 2)
            cv2.putText(frame, f"e:{error:.2f}", (x, max(y - 5, 10)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 0), 1)
        return f"CAN:{error:.3f}", msg_agua, mask_blue

    def _mejor_lata(self, mask_black):
        cnts_black, _ = cv2.findContours(mask_black, cv2.RETR_EXTERNAL,
                                         cv2.CHAIN_APPROX_SIMPLE)
        cnts_validos = [c for c in cnts_black
                        if es_lata_valida(c, cv2.boundingRect(c))[0]]
        if not cnts_validos:
            return None
        if self.last_pos_black is None:
            return max(cnts_validos, key=cv2.contourArea)

        best_can = None
        min_dist = float('inf')
        for c in cnts_validos:
            M = cv2.moments(c)
            if M["m00"] == 0:
                continue
            cx_ = int(M["m10"] / M["m00"])
            cy_ = int(M["m01"] / M["m00"])
            dist = np.hypot(cx_ - self.last_pos_black[0],
                            cy_ - self.last_pos_black[1])
            if dist < MAX_DIST_CENTROID and dist < min_dist:
                min_dist = dist
                best_can = c
        if best_can is None:
            self.last_pos_black = None
        return best_can


def detectar_rojo(frame):
    h, w = frame.shape[:2]
    hsv  = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    mask_red1 = cv2.inRange(hsv, np.array([0,   150, 80]), np.array([10,  255, 255]))
    mask_red2 = cv2.inRange(hsv, np.array([170, 150, 80]), np.array([180, 255, 255]))
    mask_red  = limpiar_mascara(cv2.bitwise_or(mask_red1, mask_red2))

    cnts_red, _ = cv2.findContours(mask_red, cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    if not cnts_red:
        return "N"

    c = max(cnts_red, key=cv2.contourArea)
    if cv2.contourArea(c) < MIN_AREA_RED:
        return "N"

    x, y, rw, rh = cv2.boundingRect(c)
    error        = compute_error(x + rw // 2, w)
    if SHOW_DEBUG:
        cv2.rectangle(frame, (x, y), (x + rw, y + rh), (0, 0, 255), 2)
        cv2.putText(frame, f"e:{error:.2f} w:{rw}", (x, max(y - 5, 10)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 255), 1)
    return f"RED:{error:.3f}:{rw}"


def hilo_frontal(pipe_can, pipe_agua):
    pipe_can.conectar()
    pipe_agua.conectar()

    cap = abrir_camara(CAM_FRONTAL, "Front")
    if cap is None:
        return
    for _ in range(20):
        cap.read()
    detector = DetectorFrontal(*calibrar_umbral(cap, n_frames=10))

    while running:
        ret, frame = cap.read()
        if not ret:
            cap.release()
            cap = abrir_camara(CAM_FRONTAL, "Front")
            if cap is None:
                return
            continue

        msg_can, msg_agua, mask_blue = detector.procesar(frame)
        pipe_agua.escribir(msg_agua)
        pipe_can.escribir(msg_can)

        publicar_debug("Front camera", frame)
        publicar_debug("Front water mask", mask_blue)

    cap.release()


def hilo_trasero(pipe_rojo):
    pipe_rojo.conectar()

    cap = abrir_camara(CAM_TRASERA, "Rear")
    if cap is None:
        return
    for _ in range(20):
        cap.read()

    while running:
        ret, frame = cap.read()
        if not ret:
            cap.release()
            cap = abrir_camara(CAM_TRASERA, "Rear")
            if cap is None:
                return
            continue

        pipe_rojo.escribir(detectar_rojo(frame))
        publicar_debug("Rear camera", frame)

    cap.release()


def main():
    global running

    pipe_can  = Pipe(PIPE_PATH)
    pipe_agua = Pipe(WATER_PIPE_PATH)
    pipe_rojo = Pipe(RED_PIPE_PATH)

    hilos = [
        threading.Thread(target=hilo_frontal, args=(pipe_can, pipe_agua), daemon=True),
        threading.Thread(target=hilo_trasero, args=(pipe_rojo,),          daemon=True),
    ]
    for t in hilos:
        t.start()

    try:
        while running and all(t.is_alive() for t in hilos):
            if not SHOW_DEBUG:
                time.sleep(0.2)
                continue
            with debug_lock:
                frames = list(frames_debug.items())
            if not frames:
                time.sleep(0.05)
                continue
            for nombre, img in frames:
                cv2.imshow(nombre, img)
            if cv2.waitKey(30) & 0xFF == 27:
                break
    except KeyboardInterrupt:
        pass

    running = False
    for t in hilos:
        t.join(timeout=2)
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
