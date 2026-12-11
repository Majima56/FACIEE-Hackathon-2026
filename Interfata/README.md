# Smart-home application and operator workflow

## Browser language and caretaker sign-in

Romanian (Română) is the default in the main interface and first-run setup.
Choose **English** to switch, or open a page with `?lang=en`. The selection is
kept in the browser and applies to live dashboard labels. The basic view also
preserves the choice as you navigate without JavaScript.

Use `caretaker` with the password you set during initialization. Existing
`admin` sign-ins and saved Caretaker/Resident card permissions are compatible.
The Caretaker card and the password-only Caretaker account keep their separate
permissions.

## LAN and web access

### Test from another device on a trusted LAN

Use the Pi's private IP address with the opt-in LAN mode:

```fish
py-ml main.py --iot-device --management-config ~/.config/faciee-demo/management.json --host 0.0.0.0 --lan-http
```

Open `http://PI_PRIVATE_IP:5000/` and enter your credentials. This mode requires
the private IP in the URL and checks the client's direct network address.
HTTP carries passwords, sessions and readings without encryption. Use this mode
on a trusted lab or home LAN during testing. The normal public access mode uses
HTTPS.

### HTTPS for regular network access

Users open the site's HTTPS link in their regular browser and sign in. The site
operator configures DNS and a certificate issued by a publicly trusted CA. The
same hostname can resolve to the Pi's private address for LAN-only access.
Personal devices need no certificate installation, browser exception, or SSH
configuration. The certificate and private key stay on the Pi or its HTTPS proxy.
For direct TLS on the Pi, store the key outside the checkout with owner-only
permissions and pass the full PEM chain to `--tls-cert`.

After initializing management once, set these two variables to the paths of
the certificate and key already issued for your hostname. The app loads those
files at startup. Certificate issuance is a separate step.

```fish
set cert /path/to/issued/fullchain.pem
set key /path/to/issued/privkey.pem
py-ml main.py --iot-device --management-config ~/.config/faciee-demo/management.json --host 0.0.0.0 --tls-cert "$cert" --tls-key "$key"
```

Replace the example paths with your certificate and key. Browse to
`https://<certificate-hostname>:5000/` from a phone or computer and sign in.
An IP-address URL requires that IP in the certificate's IP subject alternative
names. A bind address only controls listening interfaces. The app requires HTTPS
on network binds and retains loopback HTTP for local development and setup.
Remote caretaker access uses the caretaker password. Resident access uses the
same registered card scan at the home reader plus PIN on any HTTPS client.
After sign-in, the session permits dashboard and console access for up to 15
minutes. A fresh scan is required for a new resident sign-in.

For internet access, the site's DNS, certificate renewal and ingress need to
be configured separately. Keep the development listener behind the site's
HTTPS reverse proxy. Use HTTPS from the proxy to a loopback app listener and
configure the proxy to verify the app certificate. This keeps Flask's HTTPS
check independent of client-supplied forwarding headers. Private browser data
and administrative routes still require authentication. The CLI starts the
Werkzeug development server. The public deployment and production server
lifecycle remain site configuration.

A manually run demo for inspiration, not the final application or a persistent
service. It uses two Flask views over one RAM cache. `main.py` in the
repository root owns startup and data workers; `Interfata/app.py` only serves
cached state. Importing the application never contacts the IoT service, opens serial, starts a camera or
runs inference. The dashboard is read-only and authenticated for real data. System management
uses the existing caretaker password and private Pi-side storage. See the
[current RC1 integration contract](../docs/RC1-integration.md); historical
sections below may describe older public-dashboard or Basic-only behavior.

Live AI integration is now available through `--vision`; see [ai/README.md](../ai/README.md)
for the shared camera, model defaults and orientation. Keep
the existing prepared AI packages; the web requirements do not install them.

## Run

Use the existing unified uv-managed Python 3.12 interpreter on the Pi, reported
on 2026-12-10 as `~/.local/bin/python3.12` (interactive alias: `py-ml`). It is not
a project virtual environment. Do not install into `/usr/bin/python3` or run a
second serial monitor alongside this application. From the repository root:

```fish
~/.local/bin/python3.12 main.py --demo
```

If dependencies are missing, preserve the current AI package versions and
preview additions before installing. The user reports that this prepared
interpreter requires `--break-system-packages`; apply that flag only with the
explicit managed-interpreter path, never to the OS Python:

```fish
uv pip list --python ~/.local/bin/python3.12 --format freeze > /tmp/ai-before-ui.txt
uv pip install --python ~/.local/bin/python3.12 --break-system-packages --constraints /tmp/ai-before-ui.txt --dry-run -r requirements.txt
```

If resolution succeeds and the plan is acceptable, repeat the second command
without `--dry-run`, keeping the constraints. No package installation is needed
for the model-path correction or demo runtime cleanup.

Open `http://127.0.0.1:5000/`. Demo mode is visibly labelled on both pages and in
the API; all values are synthetic. It cycles through no people, an open palm,
two people and a possible fall, in eight-second phases. It never opens hardware.

For an authenticated empty dashboard with no producers (initialize the configuration first):

```fish
~/.local/bin/python3.12 main.py --management-config ~/.config/faciee-demo/management.json
```

For wireless Arduino readings through the already installed IoT service:

```fish
~/.local/bin/python3.12 main.py --iot-device esp8266-01 --management-config ~/.config/faciee-demo/management.json
```

Add `--vision` for the shared camera inference. `--iot-device` alone uses the
example/default ID `esp8266-01`; select your existing device ID if different.
`--iot-socket PATH` overrides `/run/iot-controller/control.sock`. The backend
account needs the service's existing `iot-clients` permissions. No keys, MQTT
connection, package installation or service reinstall are needed. The adapter
uses the checkout's credential-free client, falling back to the installed
`/usr/local/lib/iot-controller/iot_client.py` for demo-only copies.

The new sensor firmware and its preparation instructions are in
[Arduino to Rasp/PROTOCOL.md](../SmartHome/Arduino%20to%20Rasp/PROTOCOL.md). The existing
wireless diagnostic sketch only publishes `{"demo":true}`; it cannot provide real
sensor values to the dashboard. The sensor sketch still needs a target
build/upload and validation. Matching device/controller keys are preserved.
Local tests never query the paired hardware.

The worker starts with a full cached snapshot, then polls history with its own
cursor. It resnapshots on daemon restart, broker session changes or history gaps,
and preserves gateway receipt ages. Retained/truncated records, other devices,
old sessions and invalid payloads cannot refresh sensor state. Broker connection
alone does not establish Arduino liveness. Socket failures show disconnected and
retry reads every three seconds; caught-up polling is about twice per second.
The two-second client operation timeout may expire while the gateway is busy.
HTTP requests only read RAM, so slow IPC never runs in the request handler.

Legacy USB is still explicit, for old USB-compatible firmware only:

```fish
~/.local/bin/python3.12 main.py --serial-port /dev/ttyACM0
```

It uses `SerialArduinoSensors` at 115200 baud and may reset the board when opening
or reconnecting. It does not work with the wireless sensor sketch. IoT, USB and
synthetic demo producers are mutually exclusive. Starting without any source
logs that acquisition is disabled. The public dashboard does not send commands.
The acquisition worker also evaluates the shared software observations and
logical policies; physical actions remain blocked. Ctrl+C/SIGTERM stop producers. The demo remains manually run
at `~/Hackathon/2026/scripts/demo/`; models remain at `~/Hackathon/2026/models/`.

`--port` changes the default 5000. `--host` changes the listening interface.
Network binds require the certificate and key described above. Browser selection
changes only presentation. The included Flask server is for development and
the production deployment model is still open.

## Browser behavior

If the Device page shows stale measurements and a timed-out firmware check,
run `py-ml main.py --iot-diagnose` on the Pi. This reads three snapshots from
the installed service over six seconds and prints gateway connectivity, the
packet classification and the age of the last accepted measurement packet.
It sends no command to the Arduino and excludes raw sensor payloads and RFID
identifiers. The Device page shows this packet age separately from sample age.
History records when live Arduino packets start, go stale, and resume under
the Connection filter. Broker connection changes stay separate so the history
can show an Arduino outage even when the Pi keeps its broker connection.

If the Arduino stops publishing while the broker stays connected, the app
clears the previous device capability confirmation and cancels any in-progress
enrollment. When live packets return, it checks firmware again with `INFO`.
It does not replay a pending change or repeat a sampling restore already
attempted in the same session. Gateway snapshots can populate the display,
while resident scan evidence, automatic checks and household policy inputs
require live events.

In modern browsers, Overview, System and Device refresh their status from the
same cached state endpoint. The Device page updates firmware confirmation and
the result of a queued check without navigating away. Command results in the
API are restricted to caretakers. The basic view retains its manual refresh.

On RFID cards, wait for the reader to confirm it is armed before scanning.
Modern browsers show that confirmation and the enrollment result on the page.
After the card is saved, **Open enrolled card settings** jumps to its PIN and
role controls. The app preserves any form you are editing until you follow
that link. In the basic view, use **Refresh** to see those updates.

If the IoT source stays at **Waiting for data**, the backend may be connected to
the broker while receiving no usable sensor payload. The dashboard now displays
the adapter's reason in both views and `/api/state` as `link.message`. Diagnostic
`{"demo":true}` traffic, wrong device selection, old sessions, retained/truncated
records and invalid payloads do not become sensor readings.

Read-only check **on the Pi** (this reads the service cache, not the Arduino):

```fish
py-ml /usr/local/lib/iot-controller/iot_client.py snapshot esp8266-01
```

On 2026-12-10 the user's output showed current-session, non-retained telemetry
whose entire payload was `{"demo":true}`. This is the connection-test program,
not sensor acquisition. Updating Python/source files does not replace the program
loaded onto Arduino. The sensor program must be compiled/uploaded with the same
existing `Secrets.h`; see the firmware preparation instructions in PROTOCOL.md.
The Pi service and matching keys do not need replacement.

- `GET /`: case-insensitive Dillo User-Agent detection selects plain server-rendered
  HTML, tables, external basic CSS and a GET refresh form. No JavaScript, live
  video, modern layout or unsupported meta refresh. This is a snapshot with
  manual refresh; physical Dillo rendering/touch validation remains pending.
- Other browsers receive a responsive desktop/mobile dashboard. It starts with
  server-rendered readings, then polls `/api/state` about once per second after
  each completed request. Polling is bounded to one in-flight request, times out
  after four seconds and stops while hidden. Users can pause it or refresh
  manually. Failure changes displayed statuses to unverified/older snapshot.
- `/?view=basic` and `/?view=modern`: explicit preview/accessibility overrides.
  The basic refresh form keeps `view=basic` across refreshes.
- `GET /api/state`: raw normalized snapshot plus the same `presentation` labels
  used by both templates. A page request never performs acquisition/inference.
- Dashboard responses are not cached and vary by User-Agent. No camera stream,
  external assets, cookies or browser storage are used. Public dashboard routes
  remain read-only; optional `/manage` forms write private settings/card records
  and enqueue non-actuator device checks/configuration. RFID scan presence is
  shown without copying the UID into the shared/web state.

## Modules and integration

| File | Responsibility |
| --- | --- |
| `../main.py` | CLI configuration, one producer, web-server lifecycle |
| `../core/iot.py` | Installed gateway client, bounded history/snapshot recovery, age preservation |
| `../core/arduino.py` | Explicit legacy serial adapter; reconnect and shutdown |
| `../core/server.py` | Bind/listen, producer lifecycle and clean SIGTERM handling |
| `../core/telemetry.py` | Event schema and range checks for the cache |
| `../core/state.py` | Lock-protected latest-value state and freshness calculation |
| `../core/vision.py` | Typed per-frame result contract, no inference runtime |
| `../core/demo.py` | Explicit opt-in synthetic producer |
| `app.py` | Read-only Flask routes, browser selection and response headers |
| `presentation.py` | Shared display formatting; no acquisition or model imports |
| `templates/`, `static/` | Basic and modern presentations |

`StateStore.on_sensor_event(event, age_seconds=0)` accepts validated firmware
events from either worker. The IoT adapter expands complete snapshots into the
existing per-sensor contract and passes their gateway receipt ages. Unsupported
or invalid input does not refresh freshness. RFID contents are not copied into
web state. `/api/state` exposes transport-neutral `link` and `sensor_source`;
`serial` remains a compatibility alias for `link`. `Current` means recent valid
traffic, not authenticated user access or proof of a functioning actuator.

The `ai/worker.py` camera worker publishes directly to the same store, independently
of HTTP requests. Additional producers can use the same contract:

```python
from core.vision import HandSignal, VisionResult

# `state` is the StateStore created by main.py and passed to your worker.
state.publish_vision(VisionResult(
    source="your-worker/model-version",
    hand_signals=(HandSignal("Open palm", 0.94),),
    possible_fall=False,
    people_count=1,
))
```

These are example results, not inference code. There is deliberately no public
result-ingestion endpoint. Live MediaPipe gesture/pose/fall integration is now
implemented in source under `ai/`, pending combined target validation. Both
standalone tests remain unchanged. Live mode uses the existing runtime and model
files, without downloads or dependency upgrades. Use `None`
for unevaluated features, `()` for evaluated/no recognized hands, `False` for an
evaluated/no possible fall, and `0` for an evaluated/empty frame. Publish all
features from one processed frame; omitted features become unavailable, not
carried forward. Confidence values are finite probabilities, not proof of an
accurate prediction. No per-person identity or camera frames are retained.

Freshness uses a monotonic clock. Gas expires after five seconds, temperature and
humidity after eight seconds; acquisition activity expires after eight seconds.
PIR/relay are explicitly *last reported*: wireless snapshots include their latest
states, while legacy serial emits changes. Neither verifies physical relay state. A disconnect marks
retained values disconnected; reconnect/boot clears sensor cache. DHT read errors
clear temperature/humidity. Vision becomes stale five seconds after its frame time.
These are scaffold display timeouts, not safety policies. Vision timestamps
measure publication time for external/demo results and camera-pipe receipt time
for the live worker; inference latency is included, but sensor exposure time is
not known. The live worker uses a bounded latest-frame buffer. A stale possible fall remains
visible but loses its current-attention styling.

## Verification

```fish
~/.local/bin/python3.12 -m unittest discover -s tests -v
```

Tests use unittest, Flask's test client, a temporary Unix socket with the supplied
gateway and simulated MQTT, and a Linux pseudo-terminal for legacy pyserial.
A host C++ sketch simulation uses fake peripherals/transport. Tests never query
the paired Arduino, load its keys, or operate physical hardware.
See `../docs/Progress.md` for actual executed checks and remaining target checks.
Flask supports Python 3.12 ([upstream installation requirements](https://flask.palletsprojects.com/en/stable/installation/)).
ARM64 Python 3.12 binary-only dependency resolution was checked locally; it does
not establish that packages are installed or run on the Pi. No compilation or
cross-compilation is needed for this UI scaffold.

## System management (source implementation, target checks pending)

The user requested sensor setup/checks/corrections/parameters and RFID enrollment,
deletion and role assignment, selecting **Caretaker** and **Resident** only.
This adds `/manage` to the same Flask app; no second server/service is started.
Both browser presentations share the same application shell/navigation. Management
uses server-rendered HTML, labels, tables and normal forms with no JavaScript;
modern browsers use the dashboard styling and Dillo uses basic CSS. Dillo's actual HTTP Basic
login prompt, layout and form usability still need target testing.

Create a private configuration once **on the Pi**, from the demo root:

```fish
py-ml main.py --init-management ~/.config/faciee-demo/management.json
```

This prompts twice for an caretaker password of 12–256 characters (not in
argv/history). It creates a private directory (0700) and JSON file (0600) containing
a PBKDF2 password hash and a random application secret. It never overwrites an
existing file or touches the IoT keys. Choose a new private subdirectory if the
existing directory is not private. No default caretaker password exists.

Then launch the same demo:

```fish
py-ml main.py --iot-device esp8266-01 --management-config ~/.config/faciee-demo/management.json
```

Add `--vision` if needed. Open `http://127.0.0.1:5000/manage`; the browser prompts
for username **caretaker** and the password you chose. With no config, management
returns setup instructions and no write access. The ordinary dashboard still
works without management configuration.

Plain HTTP management is restricted to loopback clients and localhost hostnames;
remote management requires HTTPS. Forwarding headers are not trusted as TLS
proof. To use the current development HTTP server from the workstation without
changing deployment/security controls, use the existing SSH access:

```fish
ssh -N -L 5001:127.0.0.1:5000 DietPi
```

Then open `http://127.0.0.1:5001/manage` on the workstation. The app must be running
on the Pi as above. This tunnel is a manually started development connection,
not a publication/deployment decision. Browser Basic credentials may remain
cached until that browser session/profile closes; no cookie session is used.
The separate resident console now supports card plus PIN as described below.
Do not copy management configuration or its SQLite database to
the kiosk account, repository, public directory or another user.

### Available operations

- **Checks:** current source/freshness and diagnostic payload explanation. With
  management enabled, the existing IoT worker automatically sends one `INFO`
  after fresh gas telemetry per connection/boot. An explicit Check button also
  queues `INFO`. HTTP handlers only enqueue work; the worker uses the existing
  local API. The page shows queued, broker accepted, device confirmed, rejected,
  timeout or uncertain outcomes. Refresh the page to see completion.
- **Parameters:** `iot-2` supports DHT interval 2000–60000 ms, gas 100–60000 ms and
  full telemetry 2000–60000 ms. All three are validated/applied atomically by the
  Arduino; matching response IDs/values confirm application. The Arduino values live in RAM and reset at reboot; following the user's later
  explicit choice, confirmed user settings persist on the Pi and are restored
  after a new compatible INFO response. A restore is attempted once per connection/
  boot, never as an immediate retry after unknown delivery. Relay states and
  actuator commands are excluded. Display freshness limits
  adapt only after a confirmed response. `iot-1` can be checked but cannot change
  intervals. The original diagnostic sketch supports neither operation.
- **Reference corrections:** temperature ±10 °C and humidity ±20 percentage
  points, obtained by comparison to a trusted reference. Raw readings stay in
  `/api/state`; corrected values are separate and used in the dashboard with a
  correction label. An optional gas ADC reference shows a raw difference, without
  creating a ppm conversion, alarm threshold, relay action or certified
  calibration. Physical MQ-2 calibration/PIR adjustments remain hardware work.
- **RFID:** enter a label/role, explicitly start a 60-second enrollment window,
  then scan the card and refresh. Only a new, recent live scan after arming can
  enroll. Reconnect/boot/history discontinuity cancels enrollment. The registry
  can hold 256 cards; duplicate scans do not create duplicate entries. Labels and
  Caretaker/Resident roles can be changed, and deletion requires its checkbox.
  A scanned UID identifies a registered role but grants no management session or
  physical access; caretaker password authentication remains required.

The private database is beside the config, named `management.sqlite3` when the
config is `management.json`. It is created 0600. Cards are stored as keyed HMACs
of normalized UID, plus label/role; raw UIDs are never stored/displayed in the
registry. Keep both database and original config secret together for recovery:
replacing the secret prevents existing card fingerprints from matching. The
separate Arduino/Pi wireless PSKs are unrelated and are never read by management.
Card entries and Pi corrections survive restarts. Telemetry, enrollment windows,
command jobs and device parameter confirmations remain RAM-only. Stop the app
before backing up private files consistently. No general sensor history is saved.

CSRF tokens protect all writes, ten failed logins per minute throttle login
attempts, request bodies are bounded, and SQL/HTML values are parameterized/escaped.
No route executes shell commands, flashes firmware, switches relays, restarts
services or manages OS users/networks. Firmware installation still needs an
explicit separate build/upload; see the sensor program's PROTOCOL.md. Installing
an application onto the Pi cannot reprogram the diagnostic Arduino over the
currently implemented message protocol.

## Integrated workspace update — 2026-12-10

Navigation and browser selection now belong to `templates/base.html`, shared by
Overview, `/system`, `/manage` (Device), `/manage/sensors` and `/manage/cards`.
Explicit `view=basic|modern` is retained across navigation, forms and redirects.
All destinations remain available on small screens. Normal form submission
returns to the relevant workspace with a specific result notice. Basic pages
remain script-free and manually refreshed. The modern overview updates readiness
alongside readings and marks both unknown when dashboard polling fails.

`core/runtime.py` is the composition root used by `main.py` and full workflow
tests. Creating it does not start workers. `core/paths.py` centralizes the current
`SmartHome/Arduino to Rasp/`, `SmartHome/IoTNode/` and Pi client source locations.
An absent source now identifies itself as disabled instead of suggesting a USB
Arduino was configured. Existing IoT service/keys and kiosk remain unchanged.

The public System/readiness model distinguishes a missing IPC service, an offline
broker, a connected diagnostic program, waiting measurements, fresh reports and
stale/error states. A connected broker is not device readiness. Public readiness
uses RAM-only control metadata and exposes no registry labels, fingerprints or
command IDs. Device operation status is structured: queued, sending, accepted by
broker, confirmed, unknown, timed out, rejected, interrupted or applied-but-unsaved.
Controls use these capabilities/state; unsupported requests are validated again
on the backend.

The user explicitly chose **automatic restoration of saved sampling settings**.
Only ID/value-matched confirmations of a user's parameter request replace saved
intent in the private SQLite `sampling` setting. On a new connection/boot, a
fresh `iot-2` INFO check compares observed and saved values, and queues at most
one idempotent PARAMS restoration if different. An unknown restore is not retried
in that connection. A later manual status check does not create another restore.
This policy does not save speculative publications, relay outputs or actuator
commands. Arduino values still live in RAM; the Pi owns durable desired state.

System also offers the authenticated `/manage/firmware/source` download. It reads
only three canonical source files, includes instructions and SHA-256 source hashes,
and omits all provisioning files/keys. It is an Arduino IDE source project, not a
compiled image, hardware verification, signature or OTA update. Missing source
files produce an explicit unavailable response. No shell/compiler/flasher runs in
an HTTP handler.

## Resident console and household policies — 2026-12-10

The user selected **card plus a resident PIN**. In RFID cards, enroll a card, choose
Caretaker or Resident, then set its PIN (6–12 digits). Give the cardholder its
opaque sign-in name, such as `card-1`; this is the registry ID, not the UID.
Enrollment scans do not authenticate. Scan the card again normally, open
`/console`, and follow Sign in within 60 seconds. In the browser's Basic prompt,
use `card-1` as username and the PIN as password. HTTPS/localhost restrictions
and CSRF apply as for management. Native Dillo authentication remains unverified.

Sessions are RAM-only, at most 15 minutes, with a bounded 64-session cache and
ten failed PIN attempts per minute. Logout requires a fresh scan for a new
session, though browsers may retain Basic credentials. Card deletion or PIN
change revokes access; role/label changes apply on the next request. PINs use
salted PBKDF2 hashes and never travel to Arduino. A resident may change its own
PIN, arm/disarm the logical intruder alarm and request door access. Caretaker
cards may also request software gas-alert reset. Full device/registry
administration always uses the separate `admin` password.

`/manage/security` is the protected Household workspace. It shows the logical
alarm, input freshness, policy-state storage errors and bounded action outcomes.
An armed alarm with fresh motion enters its latched logical alarm state. Missing
motion becomes unknown and is reported as an input fault, never silent disarming.
Door/cutoff/ventilation requests are blocked pending confirmed hardware mappings;
an intrusion outcome does not prove a siren sounded. Resident console displays
recent outcomes as well. No physical lock, siren, relay automation or outbound
notification delivery is configured.

The existing worker now runs `core/home.py`, joining pure `sensors/` observations,
`policies/` decisions and `actions/` execution outcomes. There is no second
acquisition process. The former `sensors processed` script delegates to this
runtime; [its README](../sensors%20processed/README.md) documents inputs, thresholds,
CLI aliases and superseded behavior. Overview shows nonidentifying software
observations; public `/api/state` excludes registry identities, PINs and alarm mode.
Private SQLite additionally stores PIN hashes, logical alarm mode and gas latch.
No pending command, physical output state or actuation is restored at restart.


## RC1 sign-in, setup and event history

The CLI initialization shown above remains supported. Alternatively, launch
`py-ml main.py --setup-web ~/.config/faciee-demo/management.json`, open localhost
port 5000 and enter the printed code plus a new caretaker password. Stop the
setup process and run the main app with `--management-config` afterwards. There
is no second operator setup JSON. Existing main-only users must deliberately
initialize the caretaker configuration and enroll their card/PIN again.

Open Overview, System or History and sign in as `admin` with its password or
locally with a fresh registered card scan and its `card-ID`/PIN. Dillo native
Basic remains available; form sign-in requires cookies. Full device/registry
management is password-only. Resident/Caretaker card household permissions
remain unchanged. Browser cookie logout clears the session; Basic credentials
may remain cached. Real data is not accessible without setup/authentication.

History records live events, not synthetic or gateway recovery snapshots, and
keeps periodic DHT/gas samples at a one-minute maximum rate per sensor group
(except DHT error changes). The default path is `$XDG_STATE_HOME/hearth/history.db`
or `~/.local/state/hearth/history.db`; use `--history-path PATH` or `--no-history`.
The history directory must be private and owned by the application account.
Use `/history` or `/api/history?kind=gas&limit=100&before=ID`; the cursor is exclusive.
No UID, PIN or camera frame is stored. Policy and action outcomes are not physical
actuator confirmations. History and actual Dillo authentication still need target
verification.

## Automations, emergency help and notifications — 2026-12-11

Caretaker pages (admin password): **Automations** (`/manage/automation`) sets the
thermostat thresholds, hysteresis, presence window, motion lighting and the
emergency/lights-off gestures; **Notifications** (`/manage/notifications`) sets the
webhook URL, e-mail (SMTP) contacts, message language and whether low-importance
messages are sent, shows the last delivery result per channel and sends a test.
**Household** additionally shows the gas/alarm start-up parameters (read-only) and
offers “Send emergency alert”, “Acknowledge emergency” and lights on/off. The
resident console offers “I need help now”, acknowledgement and lights on/off.
Overview (modern and basic) shows emergency, logical alarm, presence, thermostat
and lights cards; the modern view updates them with the existing polling.

Webhook payload (POST, `application/json`):

```json
{"source": "hearth", "event": "emergency_help", "importance": "high", "alarm": true,
 "title": "…", "message": "…", "data": {"source": "gesture"}, "time": "2026-12-11T12:00:00+00:00"}
```

Events: `emergency_help`, `emergency_acknowledged`, `intrusion_alert`, `gas_alert`,
`possible_fall` (high); `heating_on/off`, `cooling_on/off`, `lights_on/off` (low);
`test`. Gestures require `--vision`. Thermostat and lights are logical states;
no heater, fan, window or lamp output is configured.

## Hearth-Berry name and warm theme — 2026-12-11

The interface is named **Hearth-Berry**. Only user-visible text changed (titles,
logo, Basic-auth realm, e-mail subject/body, webhook `source: "hearth-berry"` and
User-Agent, firmware ZIP name). Internal identifiers are unchanged on purpose:
cookies (`hearth_session`, `hearth_language`, `hearth_login_csrf`) and the history
path `~/.local/state/hearth/history.db`, so existing sessions and history remain.

`dashboard.css` (modern browsers) uses a berry/honey/cream palette, the shield
emblem `static/hearth-berry.svg`, a faint repeating `static/motif.svg` background
and dashed "stitched" panel edges. `basic.css` (Dillo kiosk, designed for the
800×480 7-inch display) uses only colours, solid/dashed borders, padding and font
sizes; the brand bar and "knitted" ribbon are tables with DejaVu glyphs
(⌂ ♥ ✿ ★ ❀ ❦ ✔), all present in fonts-dejavu-core 2.37. Status cells are coloured
and keep their text label.

## Colour themes for the modern view — 2026-12-11

The modern view offers four choices from the **Theme** menu in the top bar
(`Interfata/appearance.py`); the Dillo basic view is unaffected:

| Id | Name (ro) | Character | Stylesheets |
|---|---|---|---|
| `auto` (default) | Automat | follows the device: Raspberry Hearth, or Evening Embers when dark is preferred | `dashboard.css` + `theme-ember.css` with `media="(prefers-color-scheme: dark)"` |
| `berry` | Vatra cu zmeură | warm berry/honey/cream, motifs and stitched edges | `dashboard.css` |
| `linen` | Birou de in | beige and pastel, muted teal accent, slate sidebar, no ornaments | `dashboard.css` + `theme-linen.css` |
| `ember` | Jar de seară | warm near-black, softened light text, ember accents | `dashboard.css` + `theme-ember.css` |

`?theme=<id>` on any GET sets the `hearth_theme` cookie (one year, HttpOnly,
SameSite=Lax); unknown values are ignored. All colours in `dashboard.css` are
custom properties; a theme file overrides only those (plus a few ornament rules in
Linen), so new components must use the variables, not literal colours.

The page declares `<meta name="color-scheme">` (`light dark` for Automatic, `only
light` for the light themes, `dark` for Embers) and `<meta name="darkreader-lock">`.
Because the application ships its own dark theme, these ask the browser's forced
dark mode and the Dark Reader extension not to recolour it; extensions that ignore
both hints can still alter it. Sign-out is a styled button in the same top bar.

## Caretaker video page — 2026-12-11

`/manage/vision` (nav "Video and AI", caretaker only) replaces the overview's AI
observations section. Modern view: `vision.js` polls `/manage/vision/live` (cards
plus the newest frame id and markers, about three times a second), loads
`/manage/vision/frame.jpg?seq=<id>` and draws markers in an SVG layer. Each AI card
is a switch (`data-marker-toggle`: `hands`, `people`, `fall`) for its marker layer;
the state lives only in the page. Pause stops polling, and the server then stops
keeping frames after 10 s. Marker colours (`--mark-*`) are the same in every theme
so they stay recognisable on camera images. Basic view: text table only.

## Care alerts and doors/lights pages — 2026-12-11

- `/manage/care` (`care.html`): switches and limits for each care alert, a status
  table (off, sensor unavailable, monitoring, recent alert), and the reasons why
  psychosis detection and the FAST speech check are not offered. Saving applies at
  once through `HomeEngine.configure_care`.
- `/manage/outputs` (`outputs.html`): Arduino modules (with firmware-confirmed pins),
  door/light outputs (module, pin, triggers, last command, test buttons), the
  add/edit form (`?edit=<id>`) and light-alert events. All ordinary forms with CSRF,
  caretaker-only; works in the Dillo basic view.
- Console, Household and Automations texts change when outputs are configured. New
  strings are in `ro.json`; the Romanian UI uses "îngrijitor" for caretaker.

## Firmware bundles on the System page — 2026-12-11

The Firmware setup section offers per-OS bundle links (no credentials), a POST form
with the caretaker password for a bundle with credentials (only after
`store_credentials.py` ran on the Pi) and the plain Arduino IDE source archive.
Route: `/manage/firmware/source` (`?os=windows|linux|macos`). Errors return to the
System page with `firmware_error=<code>`. Caretaker-only; ordinary forms for Dillo.
