# Software sensors and household policies

Updated 2026-12-10. This directory's original script is now a compatibility
entrypoint into the same application as `main.py`. It defaults to the installed
wireless IoT service; it does not start a second acquisition implementation.

From the repository root, using the existing Pi interpreter:

```fish
py-ml 'sensors processed/procesare_senzori_alerte.py' --iot-device esp8266-01 --management-config ~/.config/faciee-demo/management.json
```

Create the private management configuration first as described in
[Interfata/README.md](../Interfata/README.md). Omit `--management-config` for
read-only observation without a registry, resident console or durable policy
state. The program runs in the foreground; Ctrl+C/SIGTERM stop its workers.
It does not install a service or change the kiosk. Do not run both entrypoints
against the same private database. The shared runtime opens one sensor source,
one HTTP listener and optionally the existing vision worker.

| Location | Responsibility | Inputs and outputs |
| --- | --- | --- |
| `core/iot.py` | Wireless acquisition through the existing local service | Validated device events, preserving gateway and device-sample ages |
| `sensors/derived.py` | Software observations | Gas high-sample streak; recent motion/card activity correlation |
| `policies/gas.py` | Experimental gas-alert decisions | Observations → latch/cooldown and action intents |
| `policies/security.py` | Logical intruder alarm and access decisions | Fresh motion and authenticated requests → logical modes and intents |
| `actions/dispatcher.py` | Execution boundary and bounded outcomes | Intents → recorded or blocked outcomes; no physical executor configured |
| `core/home.py` | Orchestration on the existing acquisition worker | Queued requests, observations, policies, cached public state and private persistence |
| `core/residents.py` | Card-plus-PIN verification | Registered ordinary scan plus PIN → bounded resident session |
| `Interfata/console.py`, `Interfata/management.py` | Shared application workflows | Ordinary authenticated forms; no acquisition per HTTP request |

The software-sensor layer contains no authorization, relay writes or notification
delivery. Motion near a card scan is an observation, never proof of identity.
Gas uses raw ADC counts, not ppm: defaults are high 400, reset level 300, three
distinct samples and manual reset. These preserve the old prototype's starting
thresholds, not validated protection. Freshness gaps reset the high-sample streak;
repeated cached snapshots cannot count as new samples. `sample_ts` identifies
real DHT/gas acquisition in the new firmware; older aggregate payloads can still
display values but cannot establish a consecutive-sample gas pattern.

Options belong to the shared CLI (`--help`):

- `--gas-high`, `--gas-low`: ADC bounds, `0 <= low < high <= 1023`.
- `--gas-consecutive`: 1–20 distinct samples, default 3.
- `--gas-cooldown`: 0–600 seconds, default 15.
- `--gas-auto-reset`: opt into clearing the software latch after fresh low input
  throughout the cooldown. Default reset requires an authenticated Administrator
  and a fresh reading at or below the reset level.
- `--arm-delay`: logical alarm exit delay, 0–300 seconds, default 30.
- Legacy aliases: `--device`, `--socket`, `--threshold`, `--safe-threshold`,
  `--auto-reset`. Other old arguments are not silently reinterpreted; consult
  the shared CLI. `--demo` supplies synthetic input; `--serial-port` is only for
  the old USB-compatible firmware.

An ordinary card scan alone never changes alarm state or requests access. A
registered card with a configured PIN can sign in to the Resident console,
arm/disarm the logical alarm, request door access and change its own PIN. An
Administrator card additionally may reset the experimental gas alert. Device,
sensor and registry administration still require the separate admin password.

Private management storage retains the logical alarm mode and gas latch across
application restarts. An interrupted exit delay restores as armed. Unknown inputs
do not clear an alert or disarm the home. No physical commands are replayed.
Storage errors are visible; administrative retry is explicit. Action outcomes
are bounded to 32 RAM entries, not a durable audit trail.

Door, gas cutoff and ventilation requests are **blocked** because no verified
physical mappings exist. Intrusion alerts are recorded software outcomes, not
confirmed siren activation. The old script's automatic relay writes, hard-coded
authorized UID, implicit RFID/light/door toggles, raw-UID logs and direct webhook
delivery have been removed. Since 2026-12-11, caretaker-configured webhook and
e-mail notifications are sent by `core/notifications.py` for selected outcomes.
Real locks, sirens, notification delivery and safe electrical states require
separate confirmed hardware/integration details. Local simulations and an AVR
build are recorded in [Progress](../docs/Progress.md); paired hardware remains
unverified for this application.
