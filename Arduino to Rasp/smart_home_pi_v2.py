#!/usr/bin/env python3
"""
Smart Home - logica si dashboard web pe Raspberry Pi (v2)
Citeste liniile JSON trimise de Arduino (osoyoo_daq.ino) pe USB serial si:
  - aplica logica pentru ADMIN, BUNICA, GAZ (MQ-2), RELEU si WATCHDOG
  - afiseaza un dashboard web in reteaua locala cu cronometrele scanarilor RFID
  - permite controlul manual al releului (cu protectie la alarma de gaz)

Modificari fata de v1:
  1. "Opreste releu" manual ramane oprit (logica automata nu il mai reporneste);
     doar "Porneste releu" manual anuleaza oprirea manuala. Gazul opreste oricum releul.
  2. tick() ruleaza intr-un thread propriu (1 /s), deci timerul bunicii, alertele si
     watchdog-ul merg si cand Arduino / cablul USB cade.
  3. Bannerul de alerta e calculat din starea curenta: dispare singur cand problema trece.
  4. Comanda de releu din dashboard poate fi protejata cu --token.

Instalare:   pip install flask pyserial
Rulare:      python3 smart_home_pi_v2.py --port /dev/ttyACM0 --token PAROLA_TA
Dashboard:   http://IP-PI:5000/?token=PAROLA_TA     (tokenul e necesar doar pentru releu)
Test rapid:  adauga --test  (30 s + 10 s)
"""

import argparse
import hmac
import json
import sys
import threading
import time
from datetime import datetime

from flask import Flask, jsonify, render_template_string, request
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


def alerta_urgente(mesaj):
    log(f"[!!! ALERTA !!!] {mesaj}")


class SmartHome:
    def __init__(self, limita_s, alerta_s, verbose=False):
        self.limita_s = limita_s
        self.alerta_s = alerta_s
        self.verbose = verbose
        self.ser = None
        self.lock = threading.Lock()
        self.serial_lock = threading.Lock()

        # admin / bunica
        self.admin_prezent = False
        self.stare_bunica = "ok"          # ok | notificata | alerta
        self.ultima_scanare = time.monotonic()
        self.moment_notificare = 0.0

        # timestamp-uri epoch pentru afisarea orei si cronometrului in dashboard
        self.last_scan_bunica_epoch = None
        self.last_scan_admin_epoch = None
        self.last_any_rfid_uid = None
        self.last_any_rfid_epoch = None

        # gaz / releu / senzori
        self.releu_pornit = None          # None = necunoscut pana vine un eveniment "relay"
        self.releu_manual_oprit = False   # True = utilizatorul a oprit releul din dashboard
        self.gaz_alarma = False
        self.are_citire_gaz = False
        self.ultima_comanda_releu = 0.0
        self.gas_raw = None
        self.dht_temp = None
        self.dht_hum = None
        self.dht_error = False
        self.pir_motion = None

        # conexiune / watchdog
        self.conectat = False
        self.ultim_rx = time.monotonic()
        self.avertizat_tacere = False

    # ---------- comunicare ----------
    def trimite(self, comanda):
        with self.serial_lock:
            if self.ser is not None:
                try:
                    self.ser.write((comanda + "\n").encode("utf-8"))
                except (serial.SerialException, OSError) as e:
                    log(f"[SERIAL] scriere esuata: {e}")

    def comanda_releu_manual(self, pornit):
        with self.lock:
            if pornit and self.gaz_alarma:
                return False, "Nu pot porni releul: alarma de gaz este activa."
            if not self.conectat or self.ser is None:
                return False, "Arduino nu este conectat pe portul serial."
            # oprirea manuala ramane in vigoare pana la un "Porneste" manual
            self.releu_manual_oprit = not pornit
            self.ultima_comanda_releu = time.monotonic()
        self.trimite("RELAY 1" if pornit else "RELAY 0")
        log("[DASHBOARD] releu " + ("PORNIT manual" if pornit else "OPRIT manual"))
        return True, "Comanda trimisa catre releu."

    # ---------- evenimente de la Arduino ----------
    def eveniment(self, ev):
        acum_mono = time.monotonic()
        acum_epoch = time.time()
        tip = ev.get("type")

        with self.lock:
            self.ultim_rx = acum_mono
            self.avertizat_tacere = False

            if tip == "boot":
                log("Arduino (re)pornit")
                self.releu_pornit = None
                self.are_citire_gaz = False
            elif tip == "dht":
                if "error" in ev:
                    self.dht_error = True
                    log("[DHT11] eroare la citire")
                else:
                    self.dht_error = False
                    self.dht_temp = ev.get("temp")
                    self.dht_hum = ev.get("hum")
                    if self.verbose:
                        log(f"[DHT11] {self.dht_temp} C, {self.dht_hum} %")
            elif tip == "gas":
                self._gaz_locked(ev["raw"])
            elif tip == "pir":
                self.pir_motion = bool(ev["motion"])
                log("[PIR] " + ("miscare detectata" if self.pir_motion else "nicio miscare"))
            elif tip == "rfid":
                self._card_locked(ev["uid"].upper(), acum_mono, acum_epoch)
            elif tip == "relay":
                self.releu_pornit = bool(ev["on"])
                log("[RELEU] " + ("PORNIT" if self.releu_pornit else "OPRIT"))
            elif tip == "error":
                log(f"[ARDUINO] eroare: {ev.get('msg')}")

    def _gaz_locked(self, raw):
        self.gas_raw = raw
        self.are_citire_gaz = True
        if self.verbose:
            log(f"[GAZ] raw={raw}")
        if not self.gaz_alarma and raw >= PRAG_GAZ_ON:
            self.gaz_alarma = True
            log(f"[GAZ] GAZ DETECTAT (raw={raw}) -> opresc releul")
        elif self.gaz_alarma and raw < PRAG_GAZ_OFF:
            self.gaz_alarma = False
            log(f"[GAZ] aer curat (raw={raw})")

    def _card_locked(self, uid, acum_mono, acum_epoch):
        self.last_any_rfid_uid = uid
        self.last_any_rfid_epoch = acum_epoch
        log(f"[RFID] UID {uid}")

        if uid == UID_ADMIN:
            self.last_scan_admin_epoch = acum_epoch
            self.admin_prezent = not self.admin_prezent
            self.stare_bunica = "ok"
            if self.admin_prezent:
                log("[ADMIN] PREZENT - monitorizarea bunicii e in pauza")
            else:
                self.ultima_scanare = acum_mono
                log("[ADMIN] NEPREZENT - monitorizare bunica activa, timer resetat")
        elif uid == UID_BUNICA:
            self.last_scan_bunica_epoch = acum_epoch
            if self.stare_bunica != "ok":
                log("[BUNICA] scanare primita - situatia revine la normal")
            else:
                log("[BUNICA] scanare inregistrata - timer resetat")
            self.ultima_scanare = acum_mono
            self.stare_bunica = "ok"
        else:
            log("[RFID] cartela necunoscuta - acces refuzat")

    # ---------- verificari periodice (thread propriu, 1 /s) ----------
    def tick(self):
        acum = time.monotonic()
        comanda_releu_dorit = None
        mesaj_notif = None
        mesaj_alerta = None

        with self.lock:
            # watchdog Arduino
            if (acum - self.ultim_rx) > TIMEOUT_ARDUINO_S and not self.avertizat_tacere:
                self.avertizat_tacere = True
                log("[WATCHDOG] Arduino nu mai trimite date! (oprirea releului la gaz NU mai functioneaza)")

            # releu: pornit doar daca nu e gaz si nu a fost oprit manual
            if self.are_citire_gaz and self.releu_pornit is not None:
                dorit = (not self.gaz_alarma) and (not self.releu_manual_oprit)
                if (self.releu_pornit != dorit
                        and acum - self.ultima_comanda_releu >= PAUZA_COMANDA_RELEU_S):
                    comanda_releu_dorit = dorit
                    self.ultima_comanda_releu = acum

            # timer bunica (doar daca adminul nu e prezent)
            if not self.admin_prezent:
                if self.stare_bunica == "ok":
                    if acum - self.ultima_scanare >= self.limita_s:
                        self.stare_bunica = "notificata"
                        self.moment_notificare = acum
                        mesaj_notif = "Bunica nu a scanat cartela de peste limita setata. Va rugam scanati cartela."
                elif self.stare_bunica == "notificata":
                    if acum - self.moment_notificare >= self.alerta_s:
                        self.stare_bunica = "alerta"
                        mesaj_alerta = "Bunica nu a raspuns la notificare! Se alerteaza adminul / urgentele."

        if comanda_releu_dorit is not None:
            self.trimite("RELAY 1" if comanda_releu_dorit else "RELAY 0")
        if mesaj_notif:
            notifica_bunica(mesaj_notif)
        if mesaj_alerta:
            alerta_urgente(mesaj_alerta)

    def snapshot(self):
        now_mono = time.monotonic()
        now_epoch = time.time()
        with self.lock:
            elapsed_since_reset = max(0.0, now_mono - self.ultima_scanare)
            watchdog_ok = (now_mono - self.ultim_rx) <= TIMEOUT_ARDUINO_S

            # alertele active se calculeaza din starea curenta (dispar singure)
            alerte = []
            if self.gaz_alarma:
                alerte.append(f"GAZ DETECTAT (raw={self.gas_raw}) - releul este oprit")
            if self.stare_bunica == "notificata":
                alerte.append("Bunica nu a scanat cartela - se asteapta scanarea")
            elif self.stare_bunica == "alerta":
                alerte.append("ALERTA: bunica nu a raspuns - se alerteaza adminul / urgentele")
            if not watchdog_ok:
                alerte.append("Arduino nu mai trimite date - oprirea automata la gaz nu este garantata")

            return {
                "server_epoch": now_epoch,
                "conectat": self.conectat,
                "watchdog_ok": watchdog_ok,
                "admin_prezent": self.admin_prezent,
                "stare_bunica": self.stare_bunica,
                "limita_s": self.limita_s,
                "alerta_s": self.alerta_s,
                "elapsed_since_reset_s": elapsed_since_reset,
                "last_scan_bunica_epoch": self.last_scan_bunica_epoch,
                "last_scan_admin_epoch": self.last_scan_admin_epoch,
                "last_any_rfid_uid": self.last_any_rfid_uid,
                "last_any_rfid_epoch": self.last_any_rfid_epoch,
                "releu_pornit": self.releu_pornit,
                "releu_manual_oprit": self.releu_manual_oprit,
                "gaz_alarma": self.gaz_alarma,
                "gas_raw": self.gas_raw,
                "dht_temp": self.dht_temp,
                "dht_hum": self.dht_hum,
                "dht_error": self.dht_error,
                "pir_motion": self.pir_motion,
                "alerte": alerte,
            }


DASHBOARD_HTML = """
<!doctype html>
<html lang="ro">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Smart Home Dashboard</title>
  <style>
    body { font-family: system-ui, Arial, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 24px; }
    .top { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 20px; }
    h1 { margin: 0; font-size: 24px; }
    .badge { padding: 6px 12px; border-radius: 999px; font-weight: 600; font-size: 13px; margin-left: 6px; }
    .ok { background: #14532d; color: #86efac; }
    .warn { background: #713f12; color: #fde047; }
    .crit { background: #7f1d1d; color: #fca5a5; }
    .muted { background: #334155; color: #cbd5e1; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 16px; }
    .card { background: #1e293b; border: 1px solid #334155; border-radius: 14px; padding: 20px; }
    .label { color: #94a3b8; font-size: 12px; text-transform: uppercase; letter-spacing: 0.05em; }
    .big { font-size: 32px; font-weight: 700; margin: 8px 0; font-variant-numeric: tabular-nums; }
    .sub { color: #cbd5e1; font-size: 14px; margin-top: 4px; }
    button { background: #2563eb; color: white; border: none; border-radius: 8px; padding: 10px 14px; font-weight: 600; cursor: pointer; margin-right: 8px; margin-top: 12px; }
    button.off { background: #475569; }
    .alert-banner { margin-bottom: 18px; padding: 14px 18px; border-radius: 12px; background: #7f1d1d; color: #fecaca; display: none; font-weight: 500; }
  </style>
</head>
<body>
  <div class="top">
    <h1>Smart Home — Dashboard Local</h1>
    <div>
      <span id="conn-badge" class="badge muted">Serial: --</span>
      <span id="wd-badge" class="badge muted">Watchdog: --</span>
    </div>
  </div>

  <div id="alert-banner" class="alert-banner"></div>

  <div class="grid">
    <div class="card">
      <div class="label">Cronometru Bunica (RFID)</div>
      <div class="big" id="clock-bunica">--:--:--</div>
      <div class="sub" id="bunica-status">Stare: --</div>
      <div class="sub" id="bunica-last-at">Ultima scanare: niciodata</div>
    </div>

    <div class="card">
      <div class="label">Status Admin (RFID)</div>
      <div class="big" id="admin-status">--</div>
      <div class="sub" id="clock-admin">De la ultima scanare Admin: --</div>
      <div class="sub" id="admin-last-at">Ultima scanare: niciodata</div>
    </div>

    <div class="card">
      <div class="label">Gaz MQ-2 &amp; Releu</div>
      <div class="big" id="gas-val">-- raw</div>
      <div class="sub" id="relay-val">Releu: --</div>
      <button onclick="setRelay(1)">Porneste Releu</button>
      <button class="off" onclick="setRelay(0)">Opreste Releu</button>
    </div>

    <div class="card">
      <div class="label">DHT11, PIR &amp; Ultimul Tag</div>
      <div class="big" id="dht-val">-- °C / -- %</div>
      <div class="sub" id="pir-val">PIR: --</div>
      <div class="sub" id="last-rfid-val">Ultimul tag RFID: --</div>
    </div>
  </div>

  <script>
    let latest = null;
    const TOKEN = new URLSearchParams(location.search).get("token") || "";

    function fmtDuration(sec) {
      if (sec === null || sec === undefined || isNaN(sec)) return "--";
      const s = Math.max(0, Math.floor(sec));
      const h = Math.floor(s / 3600);
      const m = Math.floor((s % 3600) / 60);
      const r = s % 60;
      const pad = n => String(n).padStart(2, "0");
      return h > 0 ? `${pad(h)}:${pad(m)}:${pad(r)}` : `${pad(m)}:${pad(r)}`;
    }

    function fmtTime(epochSec) {
      if (!epochSec) return "niciodata";
      return new Date(epochSec * 1000).toLocaleTimeString("ro-RO");
    }

    async function setRelay(val) {
      const res = await fetch("/api/relay", {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-Token": TOKEN},
        body: JSON.stringify({on: Boolean(val)})
      });
      const data = await res.json();
      if (!res.ok && data.message) alert(data.message);
      poll();
    }

    function renderLocalClocks() {
      if (!latest) return;
      const nowSec = Date.now() / 1000;

      if (latest.admin_prezent) {
        document.getElementById("clock-bunica").textContent = "PAUZA";
        document.getElementById("bunica-status").textContent = "Admin prezent -> monitorizare in pauza";
      } else {
        const sinceReset = latest.elapsed_since_reset_s + Math.max(0, nowSec - latest.server_epoch);
        document.getElementById("clock-bunica").textContent = fmtDuration(sinceReset);
        document.getElementById("bunica-status").textContent = `Stare: ${latest.stare_bunica.toUpperCase()} (de la ultima resetare)`;
      }
      document.getElementById("bunica-last-at").textContent = `Ultima scanare Bunica: ${fmtTime(latest.last_scan_bunica_epoch)}`;

      document.getElementById("admin-status").textContent = latest.admin_prezent ? "PREZENT" : "NEPREZENT";
      const sinceAdmin = latest.last_scan_admin_epoch ? (nowSec - latest.last_scan_admin_epoch) : null;
      document.getElementById("clock-admin").textContent = `De la ultima scanare Admin: ${fmtDuration(sinceAdmin)}`;
      document.getElementById("admin-last-at").textContent = `Ultima scanare Admin: ${fmtTime(latest.last_scan_admin_epoch)}`;
    }

    async function poll() {
      try {
        const res = await fetch("/api/state");
        latest = await res.json();

        const conn = document.getElementById("conn-badge");
        conn.textContent = latest.conectat ? "Serial: CONECTAT" : "Serial: DECONECTAT";
        conn.className = "badge " + (latest.conectat ? "ok" : "crit");

        const wd = document.getElementById("wd-badge");
        wd.textContent = latest.watchdog_ok ? "Watchdog: OK" : "Watchdog: FARA DATE";
        wd.className = "badge " + (latest.watchdog_ok ? "ok" : "warn");

        document.getElementById("gas-val").textContent = latest.gas_raw !== null ? `${latest.gas_raw} raw` : "-- raw";
        const relayTxt = latest.releu_pornit === null ? "NECUNOSCUT" : (latest.releu_pornit ? "PORNIT" : "OPRIT");
        let relayNote = "";
        if (latest.gaz_alarma) relayNote = " (BLOCAT DE GAZ)";
        else if (latest.releu_manual_oprit) relayNote = " (oprit manual)";
        document.getElementById("relay-val").textContent = `Releu: ${relayTxt}${relayNote}`;

        if (latest.dht_error) {
          document.getElementById("dht-val").textContent = "Eroare DHT11";
        } else if (latest.dht_temp !== null && latest.dht_hum !== null) {
          document.getElementById("dht-val").textContent = `${latest.dht_temp} °C / ${latest.dht_hum} %`;
        }

        document.getElementById("pir-val").textContent = `PIR: ${latest.pir_motion === null ? "--" : (latest.pir_motion ? "Miscare" : "Fara miscare")}`;
        document.getElementById("last-rfid-val").textContent = `Ultimul tag RFID: ${latest.last_any_rfid_uid || "--"} (${fmtTime(latest.last_any_rfid_epoch)})`;

        const banner = document.getElementById("alert-banner");
        if (latest.alerte && latest.alerte.length) {
          banner.style.display = "block";
          banner.textContent = latest.alerte.join("  •  ");
        } else {
          banner.style.display = "none";
        }

        renderLocalClocks();
      } catch (e) {}
    }

    setInterval(poll, 1000);
    setInterval(renderLocalClocks, 250);
    poll();
  </script>
</body>
</html>
"""


def create_app(home, token):
    app = Flask(__name__)

    @app.route("/")
    def index():
        return render_template_string(DASHBOARD_HTML)

    @app.route("/api/state")
    def api_state():
        return jsonify(home.snapshot())

    @app.route("/api/relay", methods=["POST"])
    def api_relay():
        if token:
            trimis = request.headers.get("X-Token", "")
            if not hmac.compare_digest(trimis.encode(), token.encode()):
                return jsonify({"ok": False, "message": "Token invalid. Deschide dashboardul cu ?token=..."}), 403
        payload = request.get_json(silent=True) or {}
        on = bool(payload.get("on", False))
        ok, msg = home.comanda_releu_manual(on)
        return jsonify({"ok": ok, "message": msg}), (200 if ok else 409)

    return app


def tick_worker(home):
    """Ruleaza verificarile periodice independent de conexiunea serial."""
    while True:
        try:
            home.tick()
        except Exception as e:  # nu lasam thread-ul sa moara
            log(f"[TICK] eroare: {e}")
        time.sleep(1)


def serial_worker(home, port, baud, fisier_log):
    while True:
        try:
            with serial.Serial(port, baud, timeout=0.5) as ser:
                time.sleep(2)                       # Arduino se reseteaza la deschiderea portului
                ser.reset_input_buffer()
                with home.lock:
                    home.ser = ser
                    home.conectat = True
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
        except (serial.SerialException, OSError) as e:
            with home.lock:
                home.ser = None
                home.conectat = False
            log(f"[SERIAL] {e} - reincerc in 3 s...")
            time.sleep(3)


def main():
    p = argparse.ArgumentParser(description="Smart Home - logica si dashboard web pe Raspberry Pi")
    p.add_argument("--port", default="/dev/ttyACM0", help="port serial (implicit /dev/ttyACM0)")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--host", default="0.0.0.0", help="adresa de ascultare web (0.0.0.0 = reteaua locala, 127.0.0.1 = doar Pi-ul)")
    p.add_argument("--web-port", type=int, default=5000, help="portul web (implicit 5000)")
    p.add_argument("--token", default="", help="parola pentru comanda de releu din dashboard (recomandat)")
    p.add_argument("--test", action="store_true", help="timpi scurti: 30 s + 10 s")
    p.add_argument("--verbose", action="store_true", help="afiseaza si DHT11 si gaz la fiecare citire")
    p.add_argument("--log", metavar="FISIER", help="salveaza toate evenimentele (JSON lines) in fisier")
    args = p.parse_args()

    limita = 30 if args.test else LIMITA_BUNICA_S
    alerta = 10 if args.test else ALERTA_BUNICA_S
    home = SmartHome(limita, alerta, verbose=args.verbose)
    fisier_log = open(args.log, "a", encoding="utf-8") if args.log else None

    log(f"Pornit. Port {args.port} @ {args.baud}. Web http://{args.host}:{args.web_port}. Limite: {limita}s + {alerta}s"
        + (" (MOD TEST)" if args.test else ""))
    if args.host not in ("127.0.0.1", "localhost") and not args.token:
        log("[ATENTIE] Dashboardul e in retea fara --token: oricine din retea poate porni/opri releul.")

    threading.Thread(target=serial_worker, args=(home, args.port, args.baud, fisier_log), daemon=True).start()
    threading.Thread(target=tick_worker, args=(home,), daemon=True).start()

    app = create_app(home, args.token)
    try:
        app.run(host=args.host, port=args.web_port, threaded=True)
    except KeyboardInterrupt:
        log("Oprit de utilizator.")
    finally:
        if fisier_log:
            fisier_log.close()


if __name__ == "__main__":
    sys.exit(main())
