import time
import threading
import statistics
from collections import deque

TRIG_PINS = (5, 6, 13, 19)
ECHO_PINS = (17, 27, 22, 26)

DIST_OBSTACULO_CM    = 25
DIST_MINIMA_CM       = 2
TIMEOUT_ECO          = 0.015
PAUSA_ENTRE_SENSORES = 0.015
LECTURAS_MEDIANA     = 3
SIN_ECO_CM           = 999.0


class Ultrasonicos:
    def __init__(self, trig_pins=TRIG_PINS, echo_pins=ECHO_PINS, gpiochip=0):
        import lgpio
        self.lgpio      = lgpio
        self.trig_pins  = trig_pins
        self.echo_pins  = echo_pins
        self.chip       = lgpio.gpiochip_open(gpiochip)
        self.lock       = threading.Lock()
        self.evento     = threading.Event()
        self.subida     = {}
        self.eco        = {}
        self.esperando  = None
        self.historial  = [deque([SIN_ECO_CM] * LECTURAS_MEDIANA, maxlen=LECTURAS_MEDIANA)
                           for _ in trig_pins]

        for t in trig_pins:
            lgpio.gpio_claim_output(self.chip, t, 0)
        self.callbacks = []
        for e in echo_pins:
            lgpio.gpio_claim_alert(self.chip, e, lgpio.BOTH_EDGES)
            self.callbacks.append(lgpio.callback(self.chip, e, lgpio.BOTH_EDGES, self._flanco))

        self.activo = True
        self.hilo   = threading.Thread(target=self._bucle, daemon=True)
        self.hilo.start()

    def _flanco(self, chip, gpio, level, timestamp):
        with self.lock:
            if level == 1:
                self.subida[gpio] = timestamp
            elif level == 0 and gpio in self.subida:
                self.eco[gpio] = (timestamp - self.subida.pop(gpio)) / 1000.0
                if gpio == self.esperando:
                    self.evento.set()

    def _medir(self, i):
        echo = self.echo_pins[i]
        with self.lock:
            self.eco.pop(echo, None)
            self.esperando = echo
            self.evento.clear()

        self.lgpio.gpio_write(self.chip, self.trig_pins[i], 1)
        time.sleep(0.00001)
        self.lgpio.gpio_write(self.chip, self.trig_pins[i], 0)
        self.evento.wait(TIMEOUT_ECO)

        with self.lock:
            duracion_us    = self.eco.pop(echo, None)
            self.esperando = None
        if duracion_us is None:
            return SIN_ECO_CM
        return duracion_us * 0.0343 / 2.0

    def _bucle(self):
        while self.activo:
            for i in range(len(self.trig_pins)):
                if not self.activo:
                    break
                d = self._medir(i)
                with self.lock:
                    self.historial[i].append(d)
                time.sleep(PAUSA_ENTRE_SENSORES)

    def distancias(self):
        with self.lock:
            return [statistics.median(h) for h in self.historial]

    def obstaculo(self, umbral=DIST_OBSTACULO_CM):
        for i, d in enumerate(self.distancias()):
            if DIST_MINIMA_CM < d < umbral:
                return i, d
        return None

    def cerrar(self):
        self.activo = False
        self.hilo.join(timeout=1)
        for cb in self.callbacks:
            cb.cancel()
        try:
            self.lgpio.gpiochip_close(self.chip)
        except Exception:
            pass
