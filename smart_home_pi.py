#!/usr/bin/env python3
"""
Smart Home - logica pe Raspberry Pi
Citeste liniile JSON trimise de Arduino (osoyoo_daq.ino) pe USB serial si decide:

  * ADMIN (cartela)  : fiecare scanare comuta PREZENT <-> NEPREZENT
  * BUNICA (cartela) : fiecare scanare reseteaza timerul de 1 ora
        - admin NEPREZENT + 1h fara scanare  -> NOTIFICARE (cere scanarea)
        - inca 5 min fara scanare            -> ALERTA admin / urgente
        - admin PREZENT                      -> monitorizare in pauza
        - admin pleaca                       -> timerul bunicii porneste de la 0
  * GAZ (MQ-2)       : peste prag -> releu OPRIT; sub pragul de revenire -> releu PORNIT
  * Watchdog         : daca Arduino nu mai trimite date, avertizeaza

Instalare:   pip install pyserial        (sau: sudo apt install python3-serial)
Rulare:      python3 smart_home_pi.py --port /dev/ttyACM0
Test rapid:  python3 smart_home_pi.py --port /dev/ttyACM0 --test   (30 s + 10 s)
Date brute:  python3 smart_home_pi.py --log date.jsonl --verbose

Daca primesti "Permission denied" pe port:  sudo usermod -aG dialout $USER  (apoi relogin)
"""

import argparse
import json
import sys
import time
from datetime import datetime

import serial

# ---------- CARTELE (UID in hex, majuscule, fara spatii) ----------
UID_ADMIN = "231BB5FA"
UID_BUNICA = "E3CCA90C"

# ---------- CONFIG IMPLICITA ----------
LIMITA_BUNICA_S = 3600      # 1 ora
ALERTA_BUNICA_S = 300       # 5 minute dupa notificare
PRAG_GAZ_ON = 400           # raw >= prag -> gaz detectat (calibreaza-l!)
PRAG_GAZ_OFF = 350          # raw <  prag -> aer curat (histereza, evita oscilatii)
TIMEOUT_ARDUINO_S = 10      # fara date atat timp -> avertisment
PAUZA_COMANDA_RELEU_S = 2   # minim intre doua comenzi de releu


def log(msg):
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}", flush=True)


# ---------- Notificari (aici legi mai tarziu Telegram / SMS / email) ----------
def notifica_bunica(mesaj):
    log(f"[NOTIFICARE] {mesaj}")
    # TODO: trimite notificare reala (ex. push, Telegram, buzzer, ecran)


def alerta_urgente(mesaj):
    log(f"[!!! ALERTA !!!] {mesaj}")
    # TODO: alerteaza adminul / urgentele (ex. SMS, apel, Telegram)


class SmartHome:
    def __init__(self, limita_s, alerta_s, verbose=False):
        self.limita_s = limita_s
        self.alerta_s = alerta_s
        self.verbose = verbose
        self.ser = None

        # admin / bunica
        self.admin_prezent = False
        self.stare_bunica = "ok"          # ok | notificata | alerta
        self.ultima_scanare = time.monotonic()
        self.moment_notificare = 0.0

        # gaz / releu
        self.releu_pornit = None          # None = necunoscut pana vine un eveniment "relay"
        self.gaz_alarma = False
        self.are_citire_gaz = False
        self.ultima_comanda_releu = 0.0

        # watchdog
        self.ultim_rx = time.monotonic()
        self.avertizat_tacere = False

    # ---------- comunicare ----------
    def trimite(self, comanda):
        if self.ser is not None:
            self.ser.write((comanda + "\n").encode())

    def comanda_releu(self, pornit):
        self.trimite("RELAY 1" if pornit else "RELAY 0")
        self.ultima_comanda_releu = time.monotonic()

    # ---------- evenimente de la Arduino ----------
    def eveniment(self, ev):
        self.ultim_rx = time.monotonic()
        self.avertizat_tacere = False
        tip = ev.get("type")

        if tip == "boot":
            log("Arduino (re)pornit")
            self.releu_pornit = None
            self.are_citire_gaz = False
        elif tip == "dht":
            if "error" in ev:
                log("[DHT11] eroare la citire")
            elif self.verbose:
                log(f"[DHT11] {ev['temp']} C, {ev['hum']} %")
        elif tip == "gas":
            self.gaz(ev["raw"])
        elif tip == "pir":
            log("[PIR] " + ("miscare detectata" if ev["motion"] else "nicio miscare"))
        elif tip == "rfid":
            self.card(ev["uid"].upper())
        elif tip == "relay":
            self.releu_pornit = bool(ev["on"])
            log("[RELEU] " + ("PORNIT" if self.releu_pornit else "OPRIT"))
        elif tip == "error":
            log(f"[ARDUINO] eroare: {ev.get('msg')}")
        # "ack" si altele: ignorate

    # ---------- gaz ----------
    def gaz(self, raw):
        self.are_citire_gaz = True
        if self.verbose:
            log(f"[GAZ] raw={raw}")
        if not self.gaz_alarma and raw >= PRAG_GAZ_ON:
            self.gaz_alarma = True
            log(f"[GAZ] GAZ DETECTAT (raw={raw}) -> opresc releul")
        elif self.gaz_alarma and raw < PRAG_GAZ_OFF:
            self.gaz_alarma = False
            log(f"[GAZ] aer curat (raw={raw}) -> repornesc releul")

    # ---------- cartele ----------
    def card(self, uid):
        log(f"[RFID] UID {uid}")
        if uid == UID_ADMIN:
            self.admin_prezent = not self.admin_prezent
            self.stare_bunica = "ok"   # orice notificare/alerta in curs se anuleaza
            if self.admin_prezent:
                log("[ADMIN] PREZENT - monitorizarea bunicii e in pauza")
            else:
                self.ultima_scanare = time.monotonic()
                log("[ADMIN] NEPREZENT - monitorizare bunica activa, timer resetat")
        elif uid == UID_BUNICA:
            if self.stare_bunica != "ok":
                log("[BUNICA] scanare primita - situatia revine la normal")
            else:
                log("[BUNICA] scanare inregistrata - timer resetat")
            self.ultima_scanare = time.monotonic()
            self.stare_bunica = "ok"
        else:
            log("[RFID] cartela necunoscuta - acces refuzat")

    # ---------- verificari periodice (apelat des din bucla principala) ----------
    def tick(self):
        acum = time.monotonic()

        # watchdog Arduino
        if acum - self.ultim_rx > TIMEOUT_ARDUINO_S and not self.avertizat_tacere:
            self.avertizat_tacere = True
            log("[WATCHDOG] Arduino nu mai trimite date! (oprirea releului la gaz NU mai functioneaza)")

        # releu: dorit = pornit doar daca nu e gaz (si avem cel putin o citire de gaz)
        if self.are_citire_gaz and self.releu_pornit is not None:
            dorit = not self.gaz_alarma
            if (self.releu_pornit != dorit
                    and acum - self.ultima_comanda_releu >= PAUZA_COMANDA_RELEU_S):
                self.comanda_releu(dorit)

        # timer bunica (doar daca adminul nu e prezent)
        if self.admin_prezent:
            return
        if self.stare_bunica == "ok":
            if acum - self.ultima_scanare >= self.limita_s:
                self.stare_bunica = "notificata"
                self.moment_notificare = acum
                notifica_bunica("Bunica nu a scanat cartela de peste 1 ora. Va rugam scanati cartela.")
        elif self.stare_bunica == "notificata":
            if acum - self.moment_notificare >= self.alerta_s:
                self.stare_bunica = "alerta"
                alerta_urgente("Bunica nu a raspuns la notificare! Se alerteaza adminul / urgentele.")
        # "alerta": ramane activa pana la urmatoarea scanare a bunicii


def main():
    p = argparse.ArgumentParser(description="Smart Home - logica pe Raspberry Pi")
    p.add_argument("--port", default="/dev/ttyACM0", help="port serial (implicit /dev/ttyACM0)")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--test", action="store_true", help="timpi scurti: 30 s + 10 s")
    p.add_argument("--verbose", action="store_true", help="afiseaza si DHT11 si gaz la fiecare citire")
    p.add_argument("--log", metavar="FISIER", help="salveaza toate evenimentele (JSON lines) in fisier")
    args = p.parse_args()

    limita = 30 if args.test else LIMITA_BUNICA_S
    alerta = 10 if args.test else ALERTA_BUNICA_S
    home = SmartHome(limita, alerta, verbose=args.verbose)
    fisier_log = open(args.log, "a", encoding="utf-8") if args.log else None

    log(f"Pornit. Port {args.port} @ {args.baud}. Limite: {limita}s + {alerta}s"
        + (" (MOD TEST)" if args.test else ""))

    try:
        while True:
            try:
                with serial.Serial(args.port, args.baud, timeout=0.5) as ser:
                    time.sleep(2)               # Arduino se reseteaza la deschiderea portului
                    ser.reset_input_buffer()
                    home.ser = ser
                    home.ultim_rx = time.monotonic()
                    log("Conectat la Arduino")
                    while True:
                        linie = ser.readline().decode("utf-8", errors="ignore").strip()
                        if linie.startswith("{"):
                            try:
                                ev = json.loads(linie)
                            except ValueError:
                                log(f"[?] linie JSON invalida: {linie}")
                            else:
                                if fisier_log:
                                    rec = {"host_ts": datetime.now().isoformat(timespec="seconds"), **ev}
                                    fisier_log.write(json.dumps(rec) + "\n")
                                    fisier_log.flush()
                                home.eveniment(ev)
                        home.tick()
            except (serial.SerialException, OSError) as e:
                home.ser = None
                log(f"[SERIAL] {e} - reincerc in 3 s...")
                time.sleep(3)
    except KeyboardInterrupt:
        log("Oprit de utilizator.")
    finally:
        if fisier_log:
            fisier_log.close()


if __name__ == "__main__":
    sys.exit(main())
