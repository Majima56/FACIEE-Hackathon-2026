# Smart Home – interfața Arduino ↔ Raspberry Pi

Document de predare. Partea de hardware (Arduino Mega 2560 + kit Osoyoo) și conexiunea cu
Raspberry Pi sunt gata. Aplicația (logică, dashboard, notificări) se construiește peste interfața de mai jos.

## Ce există

| Fișier | Rol |
|---|---|
| `osoyoo_daq.ino` | Firmware Arduino v1.1. Citește senzorii, trimite linii JSON, răspunde la interogări. **Nu ia nicio decizie.** |
| `arduino_link.py` | Bibliotecă Python pentru Pi: conectare, reconectare automată, evenimente, interogări, comandă releu. Include și o unealtă de test din terminal. |
| `smart_home_pi_v2.py` | Exemplu funcțional de aplicație (logică admin/bunică, gaz → releu, dashboard Flask). Are codul serial propriu și poate fi refăcut să folosească `arduino_link.py`. Referință, nu cerință. |
| `osoyoo_smart_home.ino` | Versiune veche, doar Arduino, cu logica în placă. Nu se mai folosește. |

## Conectare

- USB, port serial de obicei `/dev/ttyACM0` (nume stabil: `ls /dev/serial/by-id/`)
- 115200 baud, 8N1, linii terminate cu `\n`
- Arduino se **resetează la deschiderea portului** → aplicația așteaptă ~2 s după conectare (`arduino_link.py` face asta)
- Utilizatorul trebuie să fie în grupul `dialout`: `sudo usermod -aG dialout $USER`
- Un singur program poate deschide portul odată (închide și Serial Monitor-ul din Arduino IDE)

## Senzori și pini

| Componentă | Pin | Notă |
|---|---|---|
| MQ-2 (gaz) | A1 | Doar analogic, valoare `raw` 0–1023. Are nevoie de 1–2 min de încălzire; pragul de alarmă trebuie calibrat pe locație (în `smart_home_pi_v2.py` e 400 / 350) |
| PIR HC-SR501 | D24 | 0/1; are 30–60 s de stabilizare după pornire |
| DHT11 | D5 | Temperatură (°C, o zecimală) și umiditate (%). La eroare de citire trimite `"error":1` |
| RFID RC522 | SDA D48, RST D49, SCK D52, MOSI D51, MISO D50 | Alimentat la **3.3 V**, nu la 5 V |
| Releu (canal 1) | D4 | Canalul 2 e pe D3 (nefolosit) |

## Arduino → Raspberry Pi (o linie JSON pe eveniment)

Toate au `ts` = milisecunde de la pornirea plăcii (nu e oră reală; ora o pune Pi-ul).

| Eveniment | Exemplu | Când se trimite |
|---|---|---|
| `boot` | `{"ts":1200,"type":"boot"}` | La pornirea/resetarea plăcii |
| `dht` | `{"ts":3000,"type":"dht","temp":23.5,"hum":45}` sau `...,"error":1}` | Periodic (implicit 2 s) și la `READ DHT` |
| `gas` | `{"ts":3100,"type":"gas","raw":187}` | Periodic (implicit 1 s) și la `READ GAS` |
| `pir` | `{"ts":4000,"type":"pir","motion":1}` | La schimbare, la pornire și la `READ PIR` |
| `rfid` | `{"ts":5200,"type":"rfid","uid":"231BB5FA"}` | La fiecare scanare. UID în hex, majuscule, fără spații |
| `relay` | `{"ts":6000,"type":"relay","on":1}` | La orice schimbare, la `RELAY ..` și la `READ RELAY` |
| `info` | `{"ts":7000,"type":"info","fw":"1.1","stream":1,"dht_ms":2000,"gas_ms":1000,"relay":0,"pir":0}` | La `INFO`, `STREAM`, `INTERVAL` |
| `ack` | `{"ts":8000,"type":"ack","cmd":"PING"}` | La `PING` |
| `error` | `{"ts":9000,"type":"error","msg":"comanda necunoscuta"}` | Comandă invalidă |

`relay.on = 1` înseamnă releu activat logic. Nivelul electric e inversat dacă modulul e activ pe LOW
(`RELEU_ACTIV_LOW` în sketch).

## Raspberry Pi → Arduino (text, MAJUSCULE, terminat cu `\n`)

| Comandă | Efect |
|---|---|
| `READ DHT` / `READ GAS` / `READ PIR` / `READ RELAY` | Răspunde imediat cu evenimentul corespunzător |
| `READ ALL` | Trimite `dht`, `gas`, `pir`, `relay` |
| `RELAY 1` / `RELAY 0` | Pornește / oprește releul (răspunde cu `relay`) |
| `STREAM 1` / `STREAM 0` | Pornește / oprește trimiterea periodică DHT + gaz (PIR, RFID, releu rămân evenimente spontane). Implicit pornit |
| `INTERVAL DHT <ms>` | Perioada DHT, minim 1000 |
| `INTERVAL GAS <ms>` | Perioada gaz, minim 100 |
| `INFO` | Configurația curentă |
| `PING` | Verificare conexiune |

## Folosire în Python

```python
from arduino_link import ArduinoLink

def la_eveniment(ev):            # rulează în thread-ul de citire: păstrează-o rapidă
    if ev["type"] == "rfid":
        print("Card:", ev["uid"])

link = ArduinoLink("/dev/ttyACM0", on_event=la_eveniment)
link.start()
link.wait_connected()

print(link.read_gas())           # interogare la cerere
print(link.read_all())           # {"dht": {...}, "gas": {...}, "pir": {...}, "relay": {...}}
link.set_relay(True)
print(link.latest["dht"])        # ultima valoare primită (cache)
```

Fiecare eveniment primit în Python are în plus `host_ts` (ora Pi-ului, epoch). Metodele `read_*`, `set_relay`,
`ping`, `info` returnează evenimentul de răspuns sau `None` dacă a expirat timeout-ul sau nu e conexiune.

Test rapid din terminal, fără cod:
```
python3 arduino_link.py monitor
python3 arduino_link.py read all
python3 arduino_link.py relay 1
```

## Rămâne de făcut (partea colegului)

- Logica aplicației: admin/bunică (timer 1 h + 5 min), cartele autorizate, gaz → oprire releu
- Dashboard / interfață
- Notificări reale (SMS, Telegram etc.); acum sunt doar mesaje în terminal în `smart_home_pi_v2.py`
- Pornire automată la boot (serviciu systemd; exemplu în conversația anterioară)
- Salvarea istoricului datelor, dacă e nevoie

## De știut

- **Siguranța la gaz depinde de Pi.** Firmware-ul nu oprește releul singur. Dacă Pi-ul sau cablul USB cade, nimic nu mai oprește releul. Releul pornește **oprit** la boot, iar aplicația trebuie să-l pornească.
- Sketch-ul trebuie reîncărcat din Arduino IDE după orice modificare de pini sau de protocol.
- Dacă se schimbă protocolul, se actualizează simultan `osoyoo_daq.ino`, `arduino_link.py` și acest document.
