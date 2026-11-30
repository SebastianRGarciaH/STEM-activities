import os
import sys
import glob
import time
import threading
import cv2
import numpy as np

import vision
import master

MOSTRAR = bool(os.environ.get("DISPLAY"))
detener = threading.Event()


def conectar_esp32():
    master.ser_obj = master.abrir_serial()
    master.enviar("S")


def parar_esp32():
    master.enviar("S")
    master.cerrar_serial()


def camaras():
    rutas = sorted(glob.glob("/dev/v4l/by-path/*-video-index0")) or sorted(glob.glob("/dev/video*"))
    encontradas = 0
    for ruta in rutas:
        cap = cv2.VideoCapture(ruta, cv2.CAP_V4L2)
        if not cap.isOpened():
            cap.release()
            continue
        for _ in range(10):
            cap.read()
        ret, frame = cap.read()
        cap.release()
        if not ret:
            continue
        foto = "cam_" + os.path.basename(os.path.realpath(ruta)) + ".jpg"
        cv2.imwrite(foto, frame)
        encontradas += 1
        print(f"{ruta}\n    ({os.path.realpath(ruta)})  foto: {foto}\n")
    if encontradas == 0:
        print("No encontre camaras conectadas.")


def rojo():
    vision.SHOW_DEBUG = MOSTRAR
    cap = vision.abrir_camara(vision.CAM_TRASERA, "Rear")
    anchos = []
    print("Ctrl+C para salir\n")
    while not detener.is_set():
        ret, frame = cap.read()
        if not ret:
            continue
        msg = vision.detectar_rojo(frame)
        if msg.startswith("RED"):
            _, error, ancho = msg.split(":")
            anchos = (anchos + [int(ancho)])[-20:]
            texto = f"error={float(error):+.2f}  ancho={ancho}px  promedio={np.mean(anchos):.0f}px"
        else:
            anchos = []
            texto = "sin rojo"
        print("\r" + texto.ljust(60), end="", flush=True)
        if MOSTRAR:
            cv2.putText(frame, texto, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
            cv2.imshow("Camara trasera", frame)
            if cv2.waitKey(1) & 0xFF == 27:
                break
    print()
    cap.release()
    cv2.destroyAllWindows()


def giro():
    conectar_esp32()
    master.RED_GIRO_MAX = float("inf")
    busqueda = master.BusquedaRojo()
    girando  = threading.Event()

    def pulsos():
        while girando.is_set() and not detener.is_set():
            busqueda.update()
            time.sleep(0.08)
        master.enviar("S")

    input("Marca hacia donde apunta el robot y presiona Enter para empezar a girar...")
    girando.set()
    busqueda.reset()
    t0 = time.time()
    threading.Thread(target=pulsos, daemon=True).start()
    input("Presiona Enter cuando haya dado una vuelta completa...")
    t = time.time() - t0
    girando.clear()
    time.sleep(0.2)
    parar_esp32()
    print(f"\nVuelta completa: {t:.1f} s")
    print(f"Pon en master.py:  RED_GIRO_MAX = {t * 1.15:.1f}")


def reversa(duracion=3.0):
    conectar_esp32()
    vision.SHOW_DEBUG = False
    cap = vision.abrir_camara(vision.CAM_TRASERA, "Rear")
    print("Pon el bote rojo detras del robot, cargado hacia un lado de la imagen (no al centro).")
    print("Deja al menos 1.5 m libres atras del robot.")
    input("Presiona Enter para retroceder 3 s...")

    kalman   = master.KalmanFilter1D()
    prev     = 0.0
    errores  = []
    perdidos = 0
    t0 = ultimo = time.time()
    while time.time() - t0 < duracion and not detener.is_set():
        ret, frame = cap.read()
        dato = master.parsear_dato(vision.detectar_rojo(frame) if ret else "N")
        if dato["tipo"] != "RED":
            perdidos += 1
            if perdidos >= master.MAX_N_TOLERANCE:
                break
            continue
        perdidos = 0
        ahora  = time.time()
        dt     = ahora - ultimo
        ultimo = ahora
        e    = kalman.update(master.SIGNO_TRASERA * dato["error"])
        corr = master.Kp * e + master.Kd * (e - prev) / max(dt, 0.001)
        prev = e
        master.enviar(f"BP:{corr:.2f}")
        errores.append(abs(dato["error"]))
        print(f"error={dato['error']:+.2f}  ancho={dato['ancho']}px")
    parar_esp32()
    cap.release()

    if len(errores) < 5 or np.mean(errores[:5]) == 0:
        print("\nNo hubo suficientes datos o el bote empezo centrado. Ponlo mas hacia un lado y repite.")
    elif perdidos >= master.MAX_N_TOLERANCE or np.mean(errores[-5:]) > np.mean(errores[:5]):
        print(f"\nEl robot se alejo del bote. Cambia en master.py:  SIGNO_TRASERA = {-master.SIGNO_TRASERA}")
    else:
        print("\nEl robot se fue centrando en el bote: SIGNO_TRASERA esta bien.")


def ultras():
    from ultrasonicos import Ultrasonicos, DIST_OBSTACULO_CM, SIN_ECO_CM, DIST_MINIMA_CM
    sensores = Ultrasonicos()
    print(f"Pon la mano frente a cada sensor. * = obstaculo (< {DIST_OBSTACULO_CM} cm). Ctrl+C para salir\n")
    try:
        while not detener.is_set():
            partes = []
            for i, d in enumerate(sensores.distancias()):
                valor = "  ---  " if d >= SIN_ECO_CM else f"{d:5.1f}cm"
                marca = "*" if DIST_MINIMA_CM < d < DIST_OBSTACULO_CM else " "
                partes.append(f"[{i}] {valor}{marca}")
            print("\r" + "   ".join(partes), end="", flush=True)
            time.sleep(0.1)
    finally:
        print()
        sensores.cerrar()


MODOS = {"camaras": camaras, "rojo": rojo, "giro": giro, "reversa": reversa, "ultras": ultras}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in MODOS:
        print("Uso: python3 calibrar.py [camaras | rojo | giro | reversa | ultras]")
        return
    try:
        MODOS[sys.argv[1]]()
    except KeyboardInterrupt:
        print()
    finally:
        detener.set()
        time.sleep(0.1)
        master.enviar("S")
        master.cerrar_serial()


if __name__ == "__main__":
    main()
