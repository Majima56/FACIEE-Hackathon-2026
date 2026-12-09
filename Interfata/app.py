#!/usr/bin/env python3
"""Server web pentru senzori Arduino (DHT11, PIR, gaz, RFID, releu)."""
import threading, time
from collections import deque
from flask import Flask, jsonify, render_template, request

import serial

PORT = "/dev/ttyUSB0"    # sau /dev/ttyACM0 la Uno original
BAUD = 9600
PRAG_GAZ = 400

app = Flask(__name__)

date = {}
istoric_temp = deque(maxlen=60)
ser = None
ser_lock = threading.Lock()   # serialul e folosit și de citire, și de comenzi

def citeste_senzori():
    global ser
    while True:
        try:
            with serial.Serial(PORT, BAUD, timeout=2) as nou:
                with ser_lock:
                    ser = nou
                while True:
                    linie = nou.readline().decode("ascii", errors="ignore").strip()
                    if not linie:
                        continue
                    for pereche in linie.split(";"):
                        if ":" not in pereche:
                            continue
                        cheie, valoare = pereche.split(":", 1)
                        date[cheie] = valoare
                    if "temp" in date:
                        try:
                            istoric_temp.append(float(date["temp"]))
                        except ValueError:
                            pass
        except (serial.SerialException, OSError):
            with ser_lock:
                ser = None
            time.sleep(2)

def trimite_comanda(text):
    with ser_lock:
        if ser:
            ser.write(f"{text}\n".encode())

# --- API ---

@app.route("/api/date")
def api_date():
    gaz = int(date.get("gaz", 0) or 0)
    return jsonify({
        "temp": date.get("temp"),
        "hum": date.get("hum"),
        "gaz": gaz,
        "alarma_gaz": gaz > PRAG_GAZ,
        "miscare": date.get("miscare") == "1",
        "rfid": date.get("rfid"),
        "releu": date.get("releu") == "1",
        "istoric_temp": list(istoric_temp),
        "conectat": ser is not None,
    })

@app.route("/api/releu", methods=["POST"])
def api_releu():
    noua = "0" if date.get("releu") == "1" else "1"
    date["releu"] = noua
    trimite_comanda(f"relay:{noua}")
    return jsonify({"releu": noua == "1"})

@app.route("/")
def index():
    return render_template("index.html")

if __name__ == "__main__":
    threading.Thread(target=citeste_senzori, daemon=True).start()
    # 0.0.0.0 = accesibil din toată rețeaua, nu doar de pe Pi
    app.run(host="0.0.0.0", port=5000)