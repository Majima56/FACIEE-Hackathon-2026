# Hearth-Berry · FACIEE Smart Home

Hearth-Berry is an integrated Raspberry Pi / Arduino application for the FACIEE smart-home project.
One Python runtime owns sensor acquisition, optional camera inference, cached state
and the Flask interface. Local Dillo and modern browsers share the same backend,
settings and device operations.

**Integration draft:** see [RC1 integration contract](docs/RC1-integration.md)
for authentication, history, review decisions and remaining release gates.

## Start on the Pi

Use the existing managed interpreter (`py-ml`). From the application root:

```fish
py-ml main.py --init-management ~/.config/faciee-demo/management.json
py-ml main.py --iot-device --management-config ~/.config/faciee-demo/management.json
```

Initialize once; it prompts for a caretaker password and refuses to overwrite
an existing configuration. Add `--vision` for the prepared camera models.
Open `http://127.0.0.1:5000/`. Caretakers sign in with username `caretaker` and the password
you chose. The dashboard and APIs require authentication for real data.
For direct access from phones and other computers, run the app with its HTTPS
certificate and key. See the [LAN and web access instructions](Interfata/README.md#lan-and-web-access).

The browser opens in Romanian. Select **English** to switch languages. The choice carries across pages and live updates. Existing `admin` sign-ins continue to work.

The shared navigation provides:

- **Overview:** sensor readings, ages and optional AI observations.
- **History:** bounded, filtered persistent event and policy/action history.
- **System:** gateway/broker/firmware/readiness checks and an authenticated Arduino
  source-package download, with no pairing keys included.
- **Device:** current firmware and confirmed command outcomes.
- **Sensors:** raw readings, Pi reference corrections, sampling settings and their
  confirmed versus saved state.
- **RFID cards:** explicit timed enrollment, Caretaker/Resident roles, editing
  and deletion, plus PIN setup. UID alone never grants web administration or physical access.
- **Household:** protected logical alarm, experimental gas rules and action
  outcomes. Physical door/cutoff/ventilation requests remain blocked.
- **Resident console:** a normal registered card scan plus PIN permits logical
  alarm requests and own PIN changes. Full administration retains its separate
  password. See [sign-in and limits](Interfata/README.md#resident-console-and-household-policies--2026-12-10).

Device-confirmed sampling settings persist on the Pi and are restored after a
fresh compatible firmware check on reconnect. Unconfirmed commands are not saved
as intent. Relay states and actuator operations are never restored automatically.

## Device setup and verification

The installed wireless service and paired keys remain in use. The original
Arduino connection-test program only publishes `{"demo":true}`; it does not
acquire sensors. The System page identifies this condition and prepares the
canonical sources for an explicit local build/upload with your existing Secrets.h.
This app does not flash devices. Firmware, pin assumptions and protocol are in
[SmartHome/Arduino to Rasp/PROTOCOL.md](SmartHome/Arduino%20to%20Rasp/PROTOCOL.md).

Source locations are centralized in `core/paths.py`:

| Location | Responsibility |
| --- | --- |
| `main.py`, `core/runtime.py` | One composition root and lifecycle |
| `core/iot.py` | Existing gateway IPC, history recovery and age preservation |
| `core/state.py`, `core/management.py` | Shared readings, settings, registry and command state |
| `Interfata/` | Shared navigation, System, local and modern presentations |
| `SmartHome/Arduino to Rasp/` | Sensor application firmware and manual diagnostic adapters |
| `SmartHome/IoTNode/` | Preserved diagnostic sketch and unchanged transport |
| `iot-protocol-pi/` | Existing Pi controller-service source and interface reference |
| `ai/` | Optional shared-camera observations |
| `sensors/`, `policies/`, `actions/` | Software observations, decisions and action outcomes |
| `core/home.py`, `core/residents.py` | Worker orchestration and card-plus-PIN verification |

The former `sensors processed` script now delegates to the same runtime rather
than running another reader. [Its README](sensors%20processed/README.md) describes
the experimental thresholds, CLI options and removed implicit relay/RFID toggles.

Tests run with `py-ml -m unittest discover -s tests -v`. They include a full operator
workflow over actual local HTTP/Unix sockets with a simulated device, private
registry persistence and reconnect restoration. They do not prove physical sensor
operation or target performance. See [current evidence and gaps](docs/Progress.md).

The application is still manually launched while target verification and final
deployment remain open. No new system service, kiosk URL, firewall rule or package
upgrade is installed by these source changes. The Pi checkout is currently at
`~/Hackathon/2026/scripts/demo/`; models remain at `~/Hackathon/2026/models/`.
