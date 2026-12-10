#!/usr/bin/env python3
"""
arduino_link.py - conexiune Raspberry Pi <-> Arduino (osoyoo_daq.ino v1.1)

Aceasta e interfata dintre partea de hardware si restul aplicatiei.
Se ocupa DOAR de: conectare serial, reconectare automata, citirea evenimentelor,
interogarea senzorilor la cerere si comanda releului. Nicio logica de business.

Folosire in alt program:

    from arduino_link import ArduinoLink

    def la_eveniment(ev):               # apelat din thread-ul de citire: pastreaz-o rapida
        print(ev)

    link = ArduinoLink("/dev/ttyACM0", on_event=la_eveniment)
    link.start()
    link.wait_connected()

    print(link.read_gas())              # {"type":"gas","raw":187,"ts":...,"host_ts":...}
    print(link.read_dht())              # {"type":"dht","temp":23.5,"hum":45,...}
    link.set_relay(True)
    print(link.latest["rfid"])          # ultimul tag scanat (cache local)
    link.stop()

Test din terminal (fara cod):
    python3 arduino_link.py monitor                  # afiseaza toate evenimentele
    python3 arduino_link.py read gas                 # dht | gas | pir | relay | all
    python3 arduino_link.py relay 1                  # 1 = pornit, 0 = oprit
    python3 arduino_link.py info
    python3 arduino_link.py stream 0                 # opreste trimiterea periodica
    python3 arduino_link.py interval gas 500         # perioada gaz in ms
    python3 arduino_link.py ping

Dependinta: pyserial  (sudo apt install python3-serial   sau   pip install pyserial)
"""

import argparse
import json
import sys
import threading
import time

import serial


class ArduinoLink:
    def __init__(self, port="/dev/ttyACM0", baud=115200,
                 on_event=None, on_connect=None, on_disconnect=None, log=None):
        self.port = port
        self.baud = baud
        self.on_event = on_event            # fn(ev: dict)
        self.on_connect = on_connect        # fn()
        self.on_disconnect = on_disconnect  # fn()
        self._log = log or (lambda m: print(f"[arduino_link] {m}", file=sys.stderr, flush=True))

        self.latest = {}                    # ultimul eveniment pentru fiecare "type"
        self.last_rx = None                 # time.monotonic() al ultimei linii valide

        self._ser = None
        self._write_lock = threading.Lock()
        self._wait_lock = threading.Lock()
        self._waiters = {}                  # type -> [ {"ev": Event, "event": dict} ]
        self._connected = threading.Event()
        self._stop = threading.Event()
        self._thread = None

    # ---------- ciclu de viata ----------
    @property
    def connected(self):
        return self._connected.is_set()

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)

    def wait_connected(self, timeout=10.0):
        return self._connected.wait(timeout)

    # ---------- thread de citire + reconectare ----------
    def _run(self):
        while not self._stop.is_set():
            was_connected = False
            try:
                with serial.Serial(self.port, self.baud, timeout=0.5) as ser:
                    time.sleep(2)           # Arduino se reseteaza la deschiderea portului
                    with self._write_lock:
                        self._ser = ser
                    self.last_rx = time.monotonic()
                    self._connected.set()
                    was_connected = True
                    self._log(f"conectat la {self.port} @ {self.baud}")
                    if self.on_connect:
                        self._safe(self.on_connect)

                    while not self._stop.is_set():
                        raw = ser.readline()
                        if raw:
                            self._handle_line(raw.decode("utf-8", errors="ignore").strip())
            except (serial.SerialException, OSError) as e:
                self._log(f"eroare serial: {e}")
            finally:
                with self._write_lock:
                    self._ser = None
                self._connected.clear()
                if was_connected:
                    self._log("deconectat")
                    if self.on_disconnect:
                        self._safe(self.on_disconnect)
            if not self._stop.is_set():
                self._stop.wait(3)          # pauza inainte de reincercare

    def _safe(self, fn, *args):
        try:
            fn(*args)
        except Exception as e:              # o eroare in callback nu trebuie sa opreasca citirea
            self._log(f"eroare in callback: {e}")

    def _handle_line(self, linie):
        if not linie.startswith("{"):
            return
        try:
            ev = json.loads(linie)
        except ValueError:
            self._log(f"linie JSON invalida: {linie}")
            return
        ev["host_ts"] = time.time()         # ora Pi-ului (epoch), in plus fata de "ts" (millis Arduino)
        self.last_rx = time.monotonic()
        tip = ev.get("type")
        self.latest[tip] = ev

        with self._wait_lock:
            asteptari = self._waiters.pop(tip, [])
        for w in asteptari:
            w["event"] = ev
            w["ev"].set()

        if self.on_event:
            self._safe(self.on_event, ev)

    # ---------- trimitere / interogare ----------
    def send(self, comanda):
        """Trimite o comanda text. Returneaza True daca a fost scrisa pe serial."""
        with self._write_lock:
            if self._ser is None:
                return False
            try:
                self._ser.write((comanda.strip() + "\n").encode("utf-8"))
                return True
            except (serial.SerialException, OSError) as e:
                self._log(f"scriere esuata: {e}")
                return False

    def request(self, comanda, expect, timeout=3.0):
        """
        Trimite o comanda si asteapta raspunsul (urmatorul eveniment de tipul `expect`).
        expect = "gas"  -> returneaza dict sau None (timeout / neconectat)
        expect = ("dht","gas") -> returneaza {"dht": dict|None, "gas": dict|None}
        """
        tipuri = (expect,) if isinstance(expect, str) else tuple(expect)
        asteptari = {t: {"ev": threading.Event(), "event": None} for t in tipuri}

        with self._wait_lock:
            for t, w in asteptari.items():
                self._waiters.setdefault(t, []).append(w)

        try:
            if self.send(comanda):
                limita = time.monotonic() + timeout
                for w in asteptari.values():
                    w["ev"].wait(max(0.0, limita - time.monotonic()))
        finally:
            with self._wait_lock:           # curatam asteptarile ramase (timeout)
                for t, w in asteptari.items():
                    lista = self._waiters.get(t, [])
                    if w in lista:
                        lista.remove(w)

        rezultate = {t: w["event"] for t, w in asteptari.items()}
        return rezultate[tipuri[0]] if isinstance(expect, str) else rezultate

    # ---------- interogari de senzori ----------
    def read_dht(self, timeout=3.0):
        return self.request("READ DHT", "dht", timeout)

    def read_gas(self, timeout=3.0):
        return self.request("READ GAS", "gas", timeout)

    def read_pir(self, timeout=3.0):
        return self.request("READ PIR", "pir", timeout)

    def read_relay(self, timeout=3.0):
        return self.request("READ RELAY", "relay", timeout)

    def read_all(self, timeout=4.0):
        return self.request("READ ALL", ("dht", "gas", "pir", "relay"), timeout)

    # ---------- comenzi / configurare ----------
    def set_relay(self, pornit, timeout=3.0):
        return self.request("RELAY 1" if pornit else "RELAY 0", "relay", timeout)

    def ping(self, timeout=3.0):
        return self.request("PING", "ack", timeout)

    def info(self, timeout=3.0):
        return self.request("INFO", "info", timeout)

    def set_stream(self, activ, timeout=3.0):
        return self.request("STREAM 1" if activ else "STREAM 0", "info", timeout)

    def set_interval(self, senzor, ms, timeout=3.0):
        senzor = senzor.lower()
        if senzor not in ("dht", "gas"):
            raise ValueError("senzor trebuie sa fie 'dht' sau 'gas'")
        return self.request(f"INTERVAL {senzor.upper()} {int(ms)}", "info", timeout)


# ---------- unealta de test din linia de comanda ----------
def _main():
    p = argparse.ArgumentParser(description="Test conexiune Raspberry Pi <-> Arduino")
    p.add_argument("--port", default="/dev/ttyACM0")
    p.add_argument("--baud", type=int, default=115200)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("monitor", help="afiseaza toate evenimentele (Ctrl+C pentru iesire)")
    r = sub.add_parser("read", help="citeste un senzor la cerere")
    r.add_argument("senzor", choices=["dht", "gas", "pir", "relay", "all"])
    rl = sub.add_parser("relay", help="comanda releul")
    rl.add_argument("stare", choices=["0", "1"])
    sub.add_parser("info", help="configuratia curenta a Arduino")
    sub.add_parser("ping", help="verifica ca Arduino raspunde")
    s = sub.add_parser("stream", help="porneste/opreste trimiterea periodica DHT + gaz")
    s.add_argument("stare", choices=["0", "1"])
    i = sub.add_parser("interval", help="schimba perioada de trimitere (ms)")
    i.add_argument("senzor", choices=["dht", "gas"])
    i.add_argument("ms", type=int)
    args = p.parse_args()

    if args.cmd == "monitor":
        link = ArduinoLink(args.port, args.baud,
                           on_event=lambda ev: print(json.dumps(ev), flush=True))
        link.start()
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            link.stop()
        return 0

    link = ArduinoLink(args.port, args.baud)
    link.start()
    try:
        if not link.wait_connected(10):
            print(f"Nu ma pot conecta la {args.port}. Verifica cablul, portul si permisiunile (grupul dialout).",
                  file=sys.stderr)
            return 1
        if args.cmd == "read":
            rez = {"dht": link.read_dht, "gas": link.read_gas, "pir": link.read_pir,
                   "relay": link.read_relay, "all": link.read_all}[args.senzor]()
        elif args.cmd == "relay":
            rez = link.set_relay(args.stare == "1")
        elif args.cmd == "info":
            rez = link.info()
        elif args.cmd == "ping":
            rez = link.ping()
        elif args.cmd == "stream":
            rez = link.set_stream(args.stare == "1")
        else:
            rez = link.set_interval(args.senzor, args.ms)

        print(json.dumps(rez, indent=2))
        if rez is None:
            return 2                                    # timeout: Arduino nu a raspuns
        if args.cmd == "read" and args.senzor == "all" and not all(rez.values()):
            return 2                                    # lipseste cel putin un raspuns
        return 0
    finally:
        link.stop()


if __name__ == "__main__":
    sys.exit(_main())
