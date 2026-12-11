# Design decisions

This is a decision register, not a list of mandatory implementation features. Dates refer to the recovered history or supplied sources. New decisions should be appended or explicitly supersede earlier entries.

| ID | Status | Decision / issue | Basis |
| --- | --- | --- | --- |
| D01 | Required | Accessible IoT smart home with anti-tampering and data-theft prevention | S1 |
| D02 | Required | Target supplied Pi 4 / 4 GB / 32 GB SD and Arduino Mega kit, rather than assuming Pi 5 capacity | S2, H4 |
| D03 | Superseded by D17 | One identical web UI for local touchscreen and remote management/user interaction | S3 |
| D04 | Decided | No full desktop environment, LightDM or LXDE session for the dedicated embedded interface | H4, Dec 9 |
| D05 | Open | Web publication versus VPN publication; current VPN is for development access and does not settle product exposure | S3, H2–H4 |
| D06 | Decided / verified baseline | DietPi, ZeroTier primary remote access, key-based SSH and restrictive inbound firewall | H2–H4 |
| D07 | Decided | No offline network fallback; display and keyboard for local recovery | H3 |
| D08 | Decided / verified | Workstation-local editor with on-demand SSHFS instead of Pi-hosted VS Code backend; no boot automount | H2, H4 |
| D09 | Decided / verified environment | uv-managed Python 3.12 separate from system Python | H3, H4 |
| D10 | Decided / historical | Lightweight status monitor with compiled task collection and Python web frontend; show Python script names/arguments, hide system processes by default | H2 |
| D11 | Resolved by D18–D19 | Pi touchscreen graphical renderer/browser and startup method | H4, H5 |
| D12 | Superseded by D15 | Arduino link, firmware and peripheral integration previously open | H4 |
| D13 | Open | Camera access in uv Python 3.12; native dependency blocker | H4 |
| D14 | Open | App framework, data model, assistive functionality, roles and security controls | S1–S3, no decision found |

## Prior proposals, not accepted as implementation

- Pygame/SDL KMSDRM fullscreen test as a graphics capability probe, not a selected web UI renderer.
- Arduino USB serial detection was initially proposed; the supplied implementation now uses USB serial (D15).
- A suggested headless Picamera2 patch making the DRM preview import optional. This was not verified or confirmed as applied.
- Fish functions for on-demand SSHFS mount, unmount and status. Mount/unmount was tested; persistence of the functions is not established.
- Cleanup of preparation artifacts and package caches before imaging. Some cleanup commands were proposed; exact execution is not established.

## Superseded or historical assumptions

The initial contest preparation assumed possible ML/vision or robotics tasks and Pi 4/5 hardware. The current contest brief and Pi 4 inventory supersede that assumption. Keep reusable experiments as optional tools rather than importing their objectives into the final system.

## Record a new decision

Use an ID, date, status, decision, alternatives considered (if relevant), evidence, and impact. Record whether the user accepted it and whether the implementation was verified. Do not use a proposal to silently close an open item.

## 2026-12-09 acquisition implementation

- **D15 — Historical; superseded for wireless acquisition by D30:** USB serial with newline-delimited JSON telemetry and text commands at 115200 baud. Basis: S4–S5 and user request for a Pi sensor reader. Retained as an explicit legacy fallback requiring USB-compatible firmware.
- **D16 — Implemented in source, hardware unverified:** Arduino owns acquisition and relay execution; Pi owns future algorithms. Latest values are kept in RAM by `SensorData`; no persistence or automatic decisions. Basis: S4–S5. The RAM model is an implementation choice, not a final storage decision.

## 2026-12-09 kiosk implementation

- **D17 — Decided:** Two presentation layers, basic local server-rendered HTML/CSS and a modern remote web UI, sharing backend/state/control logic. Supersedes D03's identical-page assumption; no framework or URL selected. Basis: H5, user accepted basic local view to reduce overhead.
- **D18 — Verified and accepted:** Dillo 3.0.5 + Xorg + Matchbox, no DE/display manager/compositor. Cog was tried and reported too CPU-heavy (25% typical, 40–50% peak; normalization/workload not established). Dillo's measured idle CPU 0.00%, interactive mean 0.79%, sampled peak 1.55%, PSS 99.45 MiB; user accepted overhead. Original proposed 50 MiB target exceeded; 128 MiB was suggested but not a binding target. NetSurf/LVGL were alternatives, not selected. Basis: H5.
- **D19 — Verified:** Dedicated unprivileged `kiosk`, rootless PAM/logind session on tty8, root-owned session script and persistent `kiosk.service` enabled; blank page starts on boot and touch moves cursor. Restart/shutdown tested; intentional stop can report exit-code failure. Basis: H5.
- **D20 — Verified configuration:** nftables output restriction for UID 1001 to loopback routing, Dropbear key-only/root-denied plus `ssh-access` group allowlist. External IPv4 rejection, normal dietpi access, local HTTP and positive/negative SSH checks observed; IPv6 rule configured but not separately tested. Basis: H5.
- **D21 — Deferred:** User explicitly deferred display blanking/power settings and accepted present overhead without additional synthetic refresh tests. 1 Hz status refresh discussed; mechanism and actual workload measurements pending. Further memory tuning, cosmetic shutdown error and app-port-specific filtering are deferred. Basis: H5.
- **D22 — Open:** Actual local frontend URL, authentication model, timed refresh implementation, backend integration and final remote publication. The kiosk remains on `about:blank` until the application is ready. Basis: H5.

## 2026-12-09 dashboard scaffold

- **D23 — Implemented in source / locally tested:** Retain existing Flask UI dependency; root `main.py` owns a shared RAM cache and optional single serial worker using the unchanged `Arduino to Rasp/smart_home_pi_v2.py` reader. `/` selects basic Dillo versus responsive modern presentation by User-Agent, with query overrides. Default loopback port 5000 is configurable and remains a development candidate, not an installed kiosk endpoint. Basis: user's request for UI scaffolding, dynamic browser selection, existing interface directory and separate core entrypoint. This narrows D14/D22 for the scaffold only; production serving, authentication and publication remain open.
- **D24 — Implemented in source / integration pending:** Event callbacks feed validated cached sensor state; typed per-frame AI result hooks cover hands, possible falls and people counts. Explicit demo mode uses synthetic events. No live AI runtime/model is selected, no camera integration is claimed, and no relay control/automation or persistence is added. Basis: user's request for lightweight scaffolding and existing hardware constraints.
- **D25 — Implemented in source / Dillo target verification pending:** Modern UI polls cached state about once per second, can pause, and stops polling while hidden. Basic UI refreshes through an ordinary GET form; automatic Dillo refresh remains unresolved as recorded in D21/D22. No kiosk service, display/power or firewall changes. Basis: verified Dillo feature limits and deliberately small scaffold scope.

## 2026-12-10 boot integration preparation

- **D26 — Withdrawn after user clarification (2026-12-10):** The agent prepared demo-specific backend/kiosk boot files and readiness support, but the user clarified that `scripts/demo` is inspiration, not a persistent application deployment. Those source assets were removed from the working tree. No target installation was performed by the agent; the accepted existing kiosk service remains unchanged. This proposal is not an approved final deployment decision.
- **D27 — User-confirmed environment detail:** `py-ml` is the unified managed Python 3.12 alias, not a project virtual environment. Its absolute executable and project directory are now supplied. The target requires `--break-system-packages` for installs into that managed interpreter; retain explicit interpreter targeting and live-version constraints. No OS Python modification or AI dependency upgrade is authorized by this clarification.

## 2026-12-10 live observation integration

- **D28 — Experimental demo source / locally tested, combined target inference pending:** Complete D24's live integration using the provided gesture and fall tests: one headless rpicam-vid capture, MediaPipe gesture and pose tasks on a shared RGB frame, original temporal fall thresholds and bounded associations, and a pose-count estimate capped at four. No third detector, dependency upgrade, runtime download, preview or persistence. Opt-in `--vision` is independent of `--serial-port`; both workers share lifecycle/cache. Existing models in the shared `~/Hackathon/2026/models/` tree provide defaults. This is demo code for inspiration, not a final subsystem decision. Basis: original requested AI observations plus user report that standalone tests already work. Camera rotation remains explicitly configurable pending confirmation because the two tests differ.

## 2026-12-10 clarified demo scope

- **D29 — User-confirmed scope/layout:** The UI at `~/Hackathon/2026/scripts/demo/` is a manually run demo for inspiration, not the final implementation and not to be installed as a persistent systemd unit in its current state. Models stay separately at `~/Hackathon/2026/models/`. Resolve from that shared directory or explicit CLI overrides; do not copy models into the demo or infer their path from the demo checkout.

## 2026-12-10 existing wireless interface integration

- **D30 — User-selected / underlying service user-confirmed working:** Adapt acquisition and the illustrative dashboard to the supplied `iot-protocol-pi` local Unix-socket API. Matching provisioned keys and the installed controller service are preserved; no second MQTT controller or workstation interrogation of paired hardware. Supersedes USB-only D15 for this path; old USB remains an explicit fallback with old firmware.
- **D31 — Implemented in source / local simulation tested; new target application pending:** One full sensor telemetry payload per device, expanded into existing per-sensor events by a shared credential-free adapter; snapshot/history recovery preserves receipt age and rejects retained/old-session data. Explicit commands carry IDs and use bounded firmware duplicate suppression; no automatic command replay or dashboard actuation. This is demo integration, not a final deployment/persistence/safety policy. Basis: user's request to patch `Arduino to Rasp` and `Interfata` to the working service. Existing pin assignments preserved; D2 versus the old handoff's D24 remains unresolved hardware evidence.

## 2026-12-10 requested system management

- **D32 — User-requested / locally implemented:** Add setup/checks, reference corrections, sampling parameters and RFID enrollment/deletion/role management in the existing Flask application. User explicitly selected **Administrator and Resident** only. The new opt-in `/manage` uses ordinary forms compatible with the local presentation constraints; the dashboard remains read-only. No firmware upload, relay control or system administration command is exposed.
- **D33 — Demo implementation / target validation pending:** Private standard-library SQLite stores HMACed card identifiers plus labels/roles and Pi-side reference corrections. Explicit local config initialization creates a password hash and application secret, with private files/directory. HTTP Basic, form CSRF, a login throttle and HTTPS-or-localhost restriction protect administration. Card roles do not replace password authentication. These choices narrow the demo's open authentication/storage questions; they are not final product architecture decisions or general telemetry persistence.
- **D34 — Source extension / host simulation only:** `iot-2` adds atomic bounded sampling-interval PARAMS with ID-correlated INFO confirmation. One background worker handles checks/configuration; initial INFO follows fresh telemetry. Confirmation updates freshness timeouts; intervals remain Arduino RAM-only and are not replayed after reboot. The working wireless pairing, transport and installed service remain unchanged. The diagnostic board program still needs a separately authorized build/upload before sensor/management operations can work.

## 2026-12-10 cohesion goal follow-up

- **D35 — Explicit user choice / locally verified:** Restore saved sampling intervals automatically after a fresh compatible firmware check. Persist only device-confirmed user settings, distinguish desired from observed state, restore once per connection/boot, and do not immediately retry uncertain delivery. Relay states and actuator commands are excluded. Supersedes D34's manual reapply policy for sampling only.
- **D36 — Implemented / local workflow and browser verification:** One runtime composition root and shared application shell/navigation join Overview, System, Device, Sensors and RFID. Typed readiness separates service, broker, diagnostic firmware and actual measurements. Source paths follow the user's concurrent move into SmartHome and are centralized. The authenticated installation aid packages canonical source without credentials; no firmware upload or service deployment is authorized/performed by this decision.

## 2026-12-10 household behavior and software-sensor separation

- **D37 — User-requested / implemented in source:** Refactor `sensors processed` to use the wireless shared runtime. Separate pure observations (`sensors/`), decisions (`policies/`), execution outcomes (`actions/`) and worker orchestration (`core/home.py`). Remove the old independent reader, hard-coded UID, implicit RFID toggles and automatic relay writes. The original experimental ADC thresholds remain configurable, not calibrated safety limits. New sample timestamps prevent cached wireless snapshots from becoming multiple physical samples.
- **D38 — Explicit user choice / locally verified:** Resident console and alarm changes require **card plus resident PIN**. Roles remain Administrator and Resident. Enrollment-tagged scans cannot sign in. PIN hashes and revocable bounded RAM sessions are separate from transport pairing keys. Device/registry administration keeps its separate administrator password. Resident console permits logical alarm arm/disarm, access requests and own PIN changes; Administrator cards additionally may reset the experimental gas alert with fresh low input.
- **D39 — Source implementation / physical mapping pending:** Persist logical alarm mode and gas latch with private management state; restore interrupted arming as armed and never replay actuator commands. Door/cutoff/ventilation requests are blocked; intrusion outcomes do not claim siren execution or notification delivery. No lock/siren pin, polarity, timing or safe state is inferred from the user's household scenarios. A hardware-mapping question remains open. This supersedes earlier statements that registry roles have no household behavior, not the existing limits on physical actuation or deployment.


## RC1 reconciliation — 2026-12-10 (implementation choices pending review)

The main parent used conflicting identifiers D31–D33. Preserve the v0.5a IDs;
main's D31 operator auth, D32 history and D33 history UI are recorded in the
original parent and its Progress handoff. Their adopted elements are captured in
D40–D43 below. This is a proposed integration, not newly user-confirmed policy.

- **D40 — Integrated / pending approval and HTTP validation:** retain the canonical
  ManagementConfig administrator password and registry database. Adopt main's
  protected dashboard/history/API, browser cookies, and Dillo Basic fallback.
  Administrator password is required for full management; registered local card
  plus PIN authorizes a resident session. An Administrator card retains D38 gas
  reset permission but does not confer full management. No remote PIN-only or
  local RFID-only authentication. Real data fails closed before setup; explicit
  synthetic localhost demo remains open. This supersedes main D31 and the public
  dashboard portions of v0.5a D32/D33/D36. No final remote resident credential or
  Internet-publication choice is made.
- **D41 — Integrated / pending approval and HTTP validation:** preserve CLI admin
  initialization; adapt main's browser setup to explicit `--setup-web PATH`,
  loopback bind and terminal-issued one-time code, with no overwrite and no
  hardware workers. Both create the existing private management configuration.
  Main's legacy `setup.json` is not imported; deliberate re-enrollment is needed.
- **D42 — Integrated / partial local validation:** retain main's separate bounded
  SQLite event history and cursor API. Runtime owns lifecycle. Exclude all gateway
  recovery snapshot records, repeated board sample uptimes, and synthetic demo.
  Keep periodic gas/DHT samples at most once per minute per kind plus DHT error
  edges; retain admitted change events, link/AI transitions, policy states and
  action outcomes without identifiers. Retain the 10,000-row target (pruned every
  256 writes) and private directory/file requirements. No full security audit log.
  This supersedes main D32's age-only replay exclusion and earlier no-history
  statements; retention period and target write cost remain pending.
- **D43 — Integrated / pending HTTP validation:** adopt main's paginated history
  page/API into the v0.5a shared basic/modern shell, with same read-access gate.
  No changes to transport, actuator mapping, AI assets or deployment.

## 2026-12-11 automations, gestures and notifications (user request)

- **D44 — Requested by the user / implemented, locally tested:** thermostat
  automation based on presence: heat when someone is home and it is cold,
  ventilate/open a window when warm, stop heating when nobody is home, each change
  with a low-importance notification. Thresholds, hysteresis, presence window and
  “only an armed alarm means away” are caretaker settings in private management
  SQLite (key `automation`). Commands are logical outcomes (`recorded`) because no
  heater/fan/window/lamp output is mapped. Presence rules and defaults are this
  implementation's choice, pending user review.
- **D45 — Requested by the user / implemented, locally tested:** emergency hand
  signal sends a high-importance alarm; a lights-off gesture sends a low-importance
  notification. Default gestures (signal for help; Thumb Down) are implementation
  choices among the existing MediaPipe labels and are configurable. Console and
  caretaker buttons provide the same emergency function without the camera.
- **D46 — Requested by the user / implemented, locally tested:** outbound contacts:
  one JSON webhook and SMTP e-mail (up to five recipients), each with a
  low-importance opt-in. Secrets live in the private management database and are
  never echoed to pages. HTTPS is required except for localhost/private IP; SMTP
  requires STARTTLS/TLS except for a localhost/private relay. This supersedes the
  RC1 statement that no external notification channel is configured. The webhook
  payload format is new and has not been checked against a specific service.

## 2026-12-11 product name and visual theme (user request)

- **D47 — Requested by the user / implemented, browser-checked locally:** the
  system's displayed name is **Hearth-Berry**, with a warm berry/honey/cream theme
  and decorative safety motifs (shield emblem, homes, hearts, stitched edges).
  Internal identifiers (cookie names, history directory `hearth`) stay unchanged
  to keep existing sessions and history; the webhook `source` field changed to
  `hearth-berry`. The kiosk theme is limited to CSS 2.1 basics and DejaVu glyphs
  because Dillo 3.0.5 rendering of anything else is unverified. The reassurance
  texts describe functions (alert button/gesture, card + PIN, reading age) and make
  no safety guarantee.
- **D48 — Requested by the user / implemented, browser-checked locally:** the
  modern view offers three colour themes, Raspberry Hearth (current), Linen Desk
  (beige/pastel, sober) and Evening Embers (comfortable dark), plus a default
  Automatic choice that follows the device's light/dark preference. The choice is
  per browser (cookie), not a system setting. The page opts out of Dark Reader and
  forced browser dark mode (`darkreader-lock`, `color-scheme`) because those
  recolourings made some elements unreadable. The Dillo kiosk keeps its one theme.
- **D49 — Requested by the user / implemented, workstation-tested with synthetic
  frames:** caretakers get a video page (`/manage/vision`) with the latest
  analysed camera image and switchable detection markers (hands/gestures,
  people, possible fall); the AI observation section moved there from the
  overview, so residents and the kiosk overview no longer show vision results.
  Transport is polling of the analysed frame plus its markers (no MJPEG stream,
  no extra encoding unless rotated), frames only in memory while watched. This
  supersedes the earlier "no HTTP video endpoint" property (see Security.md).

## 2026-12-11 care alerts and door/light outputs (user request)

- **D50 — Requested by the user / implemented, workstation unit tests only:**
  caretaker alerts selectable in Manage → Care alerts (`/manage/care`), each off by
  default except falls (which keeps its earlier behaviour): late wake-up, long
  bathroom stay (PIR or camera, one sensor set so it replaces their use elsewhere),
  motionless standing (catatonia), possible loss of consciousness (lying still
  outside sleep hours or after a fall), possible seizure (rhythmic motion from every
  camera frame at quarter resolution), stroke signs per FAST (face asymmetry
  against the person's own baseline with the optional face landmarker; arm drift
  when both arms are raised). All are heuristics with uncalibrated thresholds, sent
  as high-importance notifications that ask for a check in person; none is a
  medical device. **Psychosis:** no rule detects psychotic episodes (no reliable
  observable signal from one camera and one PIR); instead an optional night
  restlessness indicator (movement in ≥70% of the minutes of a 10–180 min window
  between bed and wake time, alarm disarmed; no light flashing) reports a behaviour
  change without claiming a cause. **Abandoned:** the FAST speech criterion (no
  microphone).
  Psychosis signs versus the available sensors (one CSI camera, one PIR, RFID, no
  microphone): hallucinations, delusions and disorganised speech/thought are
  reported or heard, not seen, so they need conversation or audio; responding to
  unseen stimuli (talking to no one, startled looks) needs audio and gaze tracking
  that one ceiling/room camera at 3 fps cannot provide reliably; behavioural signs
  that are observable are covered by existing rules: psychomotor agitation and
  night-time disorganised activity (restlessness indicator) and catatonic immobility
  (catatonia rule). No validated method infers a psychotic episode from such
  movement alone, and a false "psychosis" label is harmful, so the interface names
  the observation, not the condition. **No model conversion:** the MediaPipe `.task` models are already
  float16 TFLite run by XNNPACK on the Pi's CPU; an int8 conversion would need the
  unpublished training pipeline and gives little on a Cortex-A72. The face model
  already exists on the Pi (`~/Hackathon/Hearth-Berry/models/face/`); nothing was
  downloaded. Face landmarks run about once a second and only while the stroke rule
  is on; the rhythm sampler decodes frames only while the seizure rule is on.
- **D51 — Requested by the user / implemented, host-simulated firmware and unit
  tests only:** doors and lights become configurable outputs (Manage → Doors and
  lights, `/manage/outputs`): each has a module (IoT device name) and a pin from the
  firmware allowlist (D4 relay, D22–D29), off until enabled. Doors open with a
  bounded pulse; triggers are the console/caretaker, a registered card scan and PIR
  motion while disarmed, but **card-only and motion opening are allowed only for
  doors marked interior**: exterior doors open only from the card+PIN console or by
  the caretaker. Lights can follow motion lighting and/or flash for chosen alerts
  (intrusion, gas, help request, fall and the D50 alerts) at 1 Hz, below the 3 Hz
  photosensitivity guideline, for residents who cannot hear an alarm; afterwards
  automatic lights return to their logical state. The design takes several modules,
  but the runtime starts one IoT worker, so outputs on other modules show as not
  connected. Commands are never retried; outcomes show as confirmed only after the
  Arduino replies.

## 2026-12-11 standalone firmware tool and bundles with credentials (user request)

- **D52 — Requested by the user / implemented; the Linux tool was run on the
  workstation, Windows and macOS are untested:** the System page offers one
  firmware bundle per operating system (Windows 10/11, Linux, macOS). Each bundle
  contains the sensor sources, a launcher (`Install-Arduino.bat`, `.sh` or
  `.command`), a script (`tools/install.ps1` or `tools/install.sh`), beginner
  instructions (`CITESTE-MA.txt` in Romanian, `README.txt` in English) and
  `manifest.json`. The script downloads the official arduino-cli 1.6.0 into the
  bundle folder, compares its SHA-256 with a value written in the script (from the
  official release checksum file), installs `arduino:avr` 1.8.8 and the pinned
  libraries (DHT sensor library 1.4.7, Adafruit Unified Sensor 1.1.15, MFRC522
  1.4.12) only in `.arduino/` there, compiles for `arduino:avr:mega`, lists serial
  ports (it suggests the Mega when it is recognised) and uploads only after
  confirmation. Script messages follow the interface language and are ASCII-only so
  that every console shows them correctly.
- **Credentials, chosen by the user (protected inclusion):** a bundle can include
  `SmartHome/Secrets.h`. This is a documented exception to the IoT service rule
  "never let the web backend or browsers access PSKs", limited as follows. The
  backend never reads `/etc/mosquitto/iot/psk`. An administrator runs once
  `sudo python3 SmartHome/installer/store_credentials.py --management-config …`,
  which copies only one identity's key, plus the Wi-Fi password (typed hidden or
  read from a given hostapd.conf), into `firmware-credentials.json` next to the
  management configuration (same owner, 0600, private directory). The download needs
  a caretaker session, management transport rules (HTTPS or localhost), a POST with
  CSRF and the caretaker password again (counted by the login rate limit). It is
  recorded in History as `security / firmware_credentials / downloaded` with the OS,
  without values. `--remove` withdraws the option.
