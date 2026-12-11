# Security

**Current RC1 draft:** see [RC1-integration.md](RC1-integration.md) and D40–D43.
Sections below record earlier work; descriptions of public dashboards, RFID-only
login, no history and Basic-only authentication are superseded in the draft.

Cybersecurity, anti-tampering and data-theft prevention are explicit contest objectives (S1). The preparation baseline protects the development host; it is not a complete application security design.

## Baseline and verified kiosk changes (H2–H5)

| Control | Last known state |
| --- | --- |
| Network | ZeroTier online, primary remote access |
| SSH | Dropbear 2025.89; `-s -w -G ssh-access`; new dietpi key login and kiosk denial verified |
| Inbound firewall | Default drop; allow authorized ZeroTier traffic; unsolicited physical-network inbound blocked |
| Outbound | Default accept except UID 1001 (`kiosk`) sockets routed outside `lo` are rejected by nftables; direct IPv4 isolation verified, IPv6 not explicitly tested |
| Forwarding | Blocked in preparation baseline |
| Listener binding | TCP 22 and 8765 on `0.0.0.0`; 22 also IPv6, ZeroTier 9993 also present; filtering relies on firewall |
| Kernel hardening | Redirect/source-routing/interface/systemd checks reported; some additional sysctl checks pending |
| Recovery | Local display/keyboard; no fallback network configuration |

SSH was tested inaccessible on local Wi-Fi during preparation. Pi 4 firewall rules and ZeroTier access were subsequently reported checked. Re-test both positive and negative paths after configuration changes. Verify key-only behavior and IPv6 exposure explicitly; do not infer them from an IPv4 listener listing. Exact peer addresses, interface identifiers and keys are intentionally omitted.

Earlier phone-specific ZeroTier troubleshooting found ARP and ICMP traffic but no SSH TCP SYN reaching the Pi; not resolved in recovered history. Do not weaken the firewall on that basis alone. Current phone connectivity needs independent verification if required.

## Application risks and suggested controls (not fully implemented)

| Risk | Candidate control / verification |
| --- | --- |
| Unauthorized dashboard or actuator access | Explicit authentication and authorization; least privilege; enforce permissions server-side |
| Data theft / camera privacy | Minimize collection and retention; restrict capture/stream access; avoid secrets or personal data in logs |
| Network interception | Choose authenticated encrypted transport appropriate to final deployment; review VPN trust and TLS needs |
| Malicious or malformed device messages | Validate message schema and allowed ranges; reject unknown commands; limit rates and time out safely |
| Tampered application or firmware | Track trusted releases and checksums; restrict write permissions; review physical access and update integrity |
| Cloned image identity | Regenerate/rotate unique identities and host keys where applicable; verify before concurrent deployment |
| Accidental exposure | Inspect listeners and both IPv4/IPv6 rules; probe physical LAN and unauthorized peers; minimize published ports |
| Unsafe actuation | Establish safe relay state, failure behavior and explicit authorization; test with safe loads only |
| RFID abuse | Verify reader/card technology; do not assume card UID alone provides strong authentication |
| Sensor failure or spoofing | Distinguish stale/invalid values from valid measurements; validate alarms and failure states |

These are security design candidates, not user-approved feature requirements or claims of compliance. The prototype must not be treated as a certified gas alarm, life-safety device or secure access-control system. Exact threat model, roles, credential management, data retention and response policy remain open.

## Deployment decision pending

The contest source explicitly leaves public web versus VPN publication undecided. Current ZeroTier development access does not imply a final decision. If public exposure is selected, reassess network boundaries, TLS, authentication, authorization and operational exposure before publishing. If VPN-only is selected, still enforce application-level authorization appropriate to the use case. Local touchscreen access also requires a considered trust model.

## Verification checklist (pending unless noted above)

- Inspect current firewall and listening sockets; test allowed access and blocked physical-network access, including IPv6 where applicable.
- Dropbear password login disabled by observed arguments; new dietpi key login works, kiosk login denied. Check explicit password-negative test and unauthorized VPN peers as needed; verify IPv6 and firewall persistence after reboot.
- Review outstanding kernel checks (`tcp_syncookies`, broadcast ICMP handling, `dmesg` and kernel-pointer restrictions) against the current system.
- Verify identities and host keys after image cloning; review file permissions and avoid publishing secrets.
- Once application interfaces exist, test unauthenticated/unauthorized commands, malformed messages, stale sensor input, data leakage and fail-safe behavior.

## Acquisition security review (2026-12-09)

Source inspection (S4–S5): Python bounds the line buffer to 1024 bytes, parses JSON and handles common malformed messages; DHT errors clear temperature/humidity. Firmware recognizes only PING and the two relay commands. These are partial controls, not complete schema validation or authentication.

Remaining gaps: validate event types, required fields, numeric ranges and binary flags strictly; reject unknown events; handle oversized firmware commands without interpreting a suffix; establish per-sensor freshness, disconnect/reconnect and fail-safe policy. USB serial has no application authentication or integrity protection. Restrict serial device access and physical access. The current reader prints RFID UIDs; review logging and retention before deployment. UID alone is not authentication. Relay state is firmware-reported, not physical feedback; off at startup does not establish a safe state for every load. No automatic gas or relay decisions are active. Test with safe loads only.

## Kiosk security controls (2026-12-09, H5)

- Dedicated `kiosk` UID/GID 1001, no supplementary groups, locked password, no sudo; `/home/kiosk` mode 0700. Session script owned by root, mode 0755. Xorg, Matchbox and Dillo run unprivileged; logind grants seat/device access, not broad `input`/`video` group membership. X11 TCP disabled (`-nolisten tcp`). Root-only service lifecycle commands switch VT and terminate kiosk sessions. The service is not a comprehensive sandbox; local physical access and X11 clients remain part of the threat model.
- Persistent `/etc/nftables.conf`, existing `inet filter output` chain, policy accept: `meta skuid 1001 oifname != "lo" counter reject`. Tested kiosk external IPv4 TCP blocked, dietpi same destination allowed, kiosk HTTP to 127.0.0.1:8765 returned 200. Counter increased by one on external rejection. No separate firewall daemon or iptables rules needed. `inet` covers IPv4 and IPv6, but IPv6 negative test was not performed. Verify the rule survives reboot; boot ordering of firewall versus kiosk is not explicitly enforced in the current unit.
- `/etc/default/dropbear`: `DROPBEAR_EXTRA_ARGS="-s -w -G ssh-access"`. `ssh-access` includes dietpi, excludes kiosk. Dropbear help confirmed `-G`; main process arguments verified and new dietpi key login worked; kiosk was rejected with `Permission denied (publickey)`. Existing SSH sessions survived restart. The negative key test alone does not distinguish group rejection from missing key; group allowlist and membership provide configuration evidence. Do not rely solely on password locking to block key authentication.
- Loopback routing is not a strict destination-address/port allowlist: Pi-owned non-loopback addresses may route through `lo`; other local services, Unix sockets and local proxies remain accessible subject to their own permissions. Do not treat browser UI hiding or localhost origin as authentication. Backend must enforce authentication, authorization, CSRF protections as appropriate, validation and safe actuator behavior on every interface. Dillo cookies were disabled in observed startup logs; resolve session/auth compatibility before relying on cookies. Restrict exact app endpoint once selected (deferred).

See [Kiosk.md](Kiosk.md) for reproduction and checks. No VPN identifiers, key paths or secrets are recorded here. Do not expose the diagnostic status monitor or final application publicly without an explicit deployment decision.

## Dashboard scaffold boundary — 2026-12-09

The new source scaffold is read only and binds to loopback by default. It does
not implement authentication, authorize users, choose TLS or settle publication.
Any caller who can reach the listener can read its displayed telemetry; changing
`--host` is a deliberate development-access choice. Browser detection and the
basic/modern override affect presentation only. The kiosk and firewall are
unchanged. Complete the access model before production/remote publication.

There are no relay/actuator or result-ingestion HTTP endpoints, no raw camera
frames, no browser storage or persistence, and no remote assets. The cache keeps
RFID scan presence, not UID contents. Jinja autoescaping and JS `textContent`
handle display strings. Responses disable caching, vary on User-Agent, prohibit
framing and restrict scripts/styles/connections to the same origin. Cookies and
sessions are not used; Dillo authentication compatibility remains open.

`core/telemetry.py` strictly validates recognized events, numeric ranges and binary
flags before cache updates; rejects unknown/invalid events without refreshing
freshness; tracks independent periodic sensor ages and explicit last-reported
PIR/relay values. This protects the UI cache, not the USB protocol or the supplied
reader's internal state, and does not resolve its parser-warning/logging behavior.
Opening/reconnecting serial can reset Arduino and its firmware startup state;
the serial worker is explicit opt-in. No application commands are sent. Vision
results are bounded typed inputs with expiry, but no model reliability, fall
safety or capture freshness guarantee is established. Tests and target limitations
are recorded in Progress.md.

## Live vision boundary — 2026-12-10

`--vision` now starts real local processing in source, with existing trusted model
paths and optional runtime imports. There is one headless camera process, one
latest JPEG slot, bounded parsing/association histories, and no frame/landmark
persistence or HTTP video/result-upload endpoint. Public telemetry still exposes
only aggregate labels/counts and possible-fall status. Inference latency is
included in freshness; camera-pipe receipt is not a hardware exposure guarantee.
No model output can operate relays or authenticate a person. Startup/runtime
failures are visible while other acquisition continues. Standalone user-reported
success is not validation of combined performance, safety or identity association.
No AI packages or target security controls were changed by this source update.

## Demo deployment correction — 2026-12-10

The user clarified that this is a manually run example for inspiration and must
not be installed as a persistent systemd unit in its current state. The earlier
service/drop-in/session-script assets and readiness code were withdrawn from the
working tree. No target installation or security-control change was made by the
agent. Existing kiosk isolation remains intact; future deployment and access
policy are not established by the demo. Shared model paths now point outside the
demo to the supplied `~/Hackathon/2026/models/` location.

## Existing IoT service application boundary — 2026-12-10

The user reports the wireless service working with matching device/controller
keys. The new adapter never reads/changes keys or opens MQTT; it calls the existing
local Unix API. `iot-clients` membership remains a privileged command capability,
not browser/user authentication. Both dashboard presentations remain read-only
with no socket/command forwarding route. Backend authorization for future actuator
UI remains open. `Secrets.h` is ignored; the new sketch reuses local provisioning.

Selected-device schema validation, bounded snapshot/event expansion, per-reading
receipt ages, retained/truncated rejection, current broker session checks and
restart/gap resnapshot prevent cached records from being presented as fresh live
observations. These checks do not prove sensor correctness, capture time or
physical actuator feedback. RFID UID stays out of dashboard state; manual sensor
monitors/callback caches can still contain it.

Explicit commands use a strict bounded two-field envelope and request IDs. Manual
waits require a matching ID/type; broker PUBACK remains acceptance only. Firmware
stages outside the callback, reserves a response slot and ignores four recent
completed IDs. Commands are never retried automatically. Missing replies or socket
failures can still mean uncertain execution; suppression is not durable and no
command-expiry policy exists. Network failure leaves the existing desired relay
state; startup off is not a certified safe state. No automation, persistence,
key changes, service configuration or real hardware operation was performed.

## Optional administration boundary — 2026-12-10

The user now requests management, including RFID role changes, with Administrator
and Resident roles. An explicit private config enables `/manage`; without it all
management requests return setup/unavailable, not write access. Browser HTTP Basic
checks a PBKDF2-SHA256 password hash; writes require a secret-derived CSRF token and
same-origin Origin when present. Ten failed logins per minute throttle attempts;
request bodies are bounded. Basic credentials must travel over actual HTTPS or
loopback/SSH forwarding. Forwarding headers are not accepted as proof of HTTPS.
The password file contains no IoT pairing keys and is never placed in argv.

No RFID UID can log into management. A validated live UID is HMACed before private
SQLite storage, and enrollment is explicitly armed for 60 seconds. Backfill/old
scans are rejected by receipt age/cutoff; reconnect/boot/gaps cancel the window.
Role/label lookup is available only on the protected management page; public state
still contains only scan presence. This does not make cloneable cards secure
identity credentials. Card names/roles are personal configuration: keep private
DB/config backups together and out of the repo/public directory. Changing the
application HMAC secret without a matching DB migration breaks card recognition.

SQLite stores only registry/correction data; no sensor history or pending commands
is persisted. Files are owner-only; the parent must be private. SQL binds and
Jinja escaping handle untrusted fields. `INFO` and validated parameter jobs are
bounded, run by the background worker and require matching application replies.
Unknown delivery/timeouts never trigger a retry or actuator action. No HTTP route
flashes firmware, runs shell commands or changes service, firewall, kiosk or OS
configuration. The public dashboard is still unauthenticated as before; broader
application authorization/HTTPS deployment and physical RFID threats remain open.
Password-check cost, actual Dillo authentication and Pi load need target validation.

## Cohesion follow-up — 2026-12-10

The user explicitly authorized restoring saved sampling intervals. Saved intent
is updated only on an ID/value-matched device confirmation, never on a broker ACK.
After a new compatible INFO handshake, one idempotent restoration may occur;
unknown delivery is not retried in that connection, and manual checks cannot loop
restoration. This does not restore relay state or replay actuator operations.

Shared public readiness uses RAM-only metadata and does not expose registry
labels, fingerprints or job IDs. Readiness distinguishes diagnostic traffic and
transport availability from fresh measurements. The firmware-source download is
admin protected, uses a fixed three-file allowlist and omits Secrets.h entirely;
its hashes identify source and make no signing or firmware-authenticity claim.
The app still neither flashes hardware nor reads matching IoT keys.

## Card plus PIN and policy boundaries — 2026-12-10

The user explicitly selected card plus resident PIN. This supersedes the earlier
no-resident-login statement; a UID alone still cannot log in. Only an ordinary
registered live scan with receipt age at most two seconds opens a 60-second
sign-in window. Enrollment-tagged scans cannot authenticate. PINs are 6–12 ASCII
digits, salted PBKDF2-SHA256/600000 hashes in the owner-only database, never sent
wirelessly or placed in URLs/CLI/logs. Administrator-set PIN and own-PIN-change
forms use POST/CSRF. Protected console access has the same HTTPS-or-localhost
guard as administration; remote forwarding headers are not trusted.

Resident Basic credentials are checked against bounded 15-minute RAM sessions,
at most 64, keyed by an application-secret HMAC of credentials/client context.
Ten failed authentication attempts per minute throttle PIN guesses globally.
Credential hashes/roles are re-read so deletion/PIN changes revoke and role edits
apply immediately. Logout clears session/recent scan evidence; browser Basic
credentials may remain cached. Card scans are still clonable and a PIN can be
observed; the pairing protocol does not fix those reader limitations. Pi hashing
cost and Dillo prompts still need target checks.

Resident cards may request logical alarm arm/disarm and door access; physical
access remains blocked. Administrator cards additionally may request software
gas reset with fresh-low input. Card roles never replace the separate management
password. HTTP role fields cannot confer privileges. Raw UIDs/PINs/card names and
alarm mode are excluded from public cached API. Public sensor readings remain
unauthenticated under the existing unresolved publication/access policy.

Pure observations cannot authorize access; policy intents cannot reach hardware.
The current dispatcher has no socket/serial/relay/webhook execution path. The old
processor's hard-coded UID, implicit toggles, raw-UID logs and relay writes were
removed. Logical alarm/gas latch persist privately without actuator replay;
requests/outcomes are bounded RAM-only and are not an audit log. Neither stale
motion nor missing gas evidence clears a latched policy. Real locks, sirens,
notification channels and physical tamper/fail-state validation remain open.


## RC1 access and persistence reconciliation (pending verification)

The live dashboard, system view, history and read API require a shared identity.
Administrator username `admin` uses the existing >=12-character password hash;
card-based users use `card-ID`, a 6–12 digit PIN and one ordinary registered scan
within 60 seconds. Consumed scans cannot create a fresh session; cached IoT
snapshot scans are ignored for enrollment/sign-in. Resident access is limited to
localhost/SSH forwarding; administrators can use actual HTTPS or localhost/SSH.
Neither forwarding headers nor a VPN address prove secure transport. Synthetic
localhost demo with no configuration is the only open dashboard. No remote
resident password or PIN-only sign-in has been adopted.

Modern form login uses an HttpOnly, SameSite=Strict short-lived CSRF cookie;
session cookies are opaque, HttpOnly, SameSite=Strict, Secure on actual HTTPS.
Administrator cookie sessions last one hour; resident sessions last 15 minutes,
are bound to client address/user agent, recheck registry role and credential hash,
and are revoked on sign-out, deletion or PIN change. The existing native Basic
fallback is retained for Dillo; closing its browser may be necessary to clear
cached credentials. Admin management and resident console still enforce separate
permissions and CSRF. Login throttles remain in-process and global to each
credential type, so targeted denial of service and restart bypass remain risks.
Neither cookies nor local Basic authentication are a physical-presence guarantee;
RFID cloning, observation of PINs and compromise of a local account remain risks.

Browser setup is a separate explicit localhost-only process protected by a random
terminal-issued code and exclusive configuration creation. It starts no sensors
and cannot overwrite an existing administrator file. Stop it after use. Actual
remote TLS termination, kiosk session lifecycle and accessibility alternatives
remain unapproved release gates. Do not trust reverse-proxy headers by default.

History is private, separate from management state, and accessible to authenticated
residents and administrators. It contains household activity and should be treated
as sensitive. No UID, PIN, fingerprint, image or raw credentials are recorded by
its current sources. It is not encrypted at rest or tamper-evident and does not
constitute a full audit log. Backups and physical SD card access need separate
policy. No public deployment or automatic physical action is authorized.

## Outbound notifications — 2026-12-11 (workstation-tested only)

Webhook URL and SMTP password are stored in the private management SQLite
database (0600) in clear text, like the other private settings; anyone who can
read that file or the SD card can use them. Pages show only the webhook scheme
and host and whether a password is stored; blank fields keep the stored values.
Use a dedicated webhook token and an e-mail application password, not a personal
account password. HTTPS is required for remote webhooks and STARTTLS/TLS for
remote SMTP; redirects are not followed; error messages omit URLs and server
responses. Payloads contain the event kind, a short text and small values (for
example temperature, presence, emergency source); no card IDs, names, PINs or
camera frames. Note that presence and thermostat messages reveal when the home
is empty to the receiving service; keep low-importance messages off for channels
you do not trust. Authenticated dashboard users (resident or caretaker) now see the
logical alarm state and presence on Overview and `/api/state`; anonymous access is
still limited to the synthetic localhost demo. Delivery is best effort, not a
certified alarm-receiving or emergency-call service.

## Caretaker live video view — 2026-12-11 (workstation-tested only)

At the user's request this changes the "no HTTP video endpoint" boundary stated
under *Live vision boundary* above. With `--vision` and a caretaker account,
`/manage/vision` shows the latest analysed camera image with detection markers.

- Access: the management blueprint's caretaker (admin) check, HTTPS or localhost
  only. Residents, the synthetic demo and unauthenticated requests get no image;
  an unauthorised poll does not start publication.
- Retention: `ai/feed.py` keeps at most 3 analysed frames in memory, only while a
  caretaker polled within the last 10 s; otherwise frames are discarded and the
  worker does not encode or copy any. Frames older than 30 s are never served;
  the slot is cleared when the worker stops. No frame or landmark is written to
  disk, history, logs or notifications; responses are `Cache-Control: no-store`.
- Content: the JPEG the AI analysed (re-encoded only when `--camera-rotation` is
  set) and normalised marker coordinates. Frame ids are digits only (404 otherwise).
- The Dillo basic view shows only the text observations, never the image.

Remaining risks: anyone holding the caretaker password, or a caretaker session,
can watch the camera while the application runs, so the camera's field of view
should exclude private areas, and remote access must stay behind TLS (no
plaintext remote HTTP, as before). Bandwidth and Pi CPU with a real viewer are
untested.

## Door and light outputs, care alerts — 2026-12-11 (workstation-tested only)

- Physical outputs now exist (D51). Every output is off until a caretaker adds and
  enables it; pins outside the firmware allowlist are refused by both the Pi and the
  Arduino; every listed pin is written off at boot; pulses end off even offline.
- Door policy: a card UID alone is not authentication and motion is not consent, so
  card-only and motion triggers are refused by validation for doors not marked
  interior. Exterior doors open only from an authenticated card+PIN console session
  or a caretaker session (including the page's test button). Remote caretaker access
  still requires HTTPS or localhost; opening an entrance remotely is therefore
  possible for the caretaker and should be considered before enabling an exterior
  door. Automatic door opening has a 10 s cooldown and runs on motion only while the
  alarm is disarmed.
- Commands are not retried; a lost reply is reported as timed out or unknown, never
  as success. A command queued for a module that has not confirmed its pins in the
  current session is refused.
- The bathroom rule can use the camera; frames are still never stored, but this is a
  privacy decision for the resident. Care alerts are untrusted heuristics, not safety
  or medical functions; notification texts ask for a check in person.
- Not verified: wiring, voltages, safe state of door strikes/lamp drivers, behaviour
  of the real relay/door hardware, false-alarm rates of the care rules.

## Firmware bundles with credentials — 2026-12-11 (D52, user-chosen exception)

- What is exposed: a bundle with credentials carries the IoT Wi-Fi passphrase and one
  device's TLS-PSK. With them an attacker can join the IoT network and impersonate the
  Arduino (fake telemetry, suppressed or false alarms). The broker's full PSK database
  and the controller key stay root-only; the web backend never reads them.
- Controls: offered only after an administrator stored that device's provisioning
  with `store_credentials.py` (sudo, 0600, private directory, same owner as the
  management configuration); caretaker session over HTTPS or localhost; POST with
  CSRF; caretaker password re-entered and rate-limited; `Cache-Control: no-store`;
  History records each release without values; instructions tell the user to delete
  the folder and archive and to rotate keys if a bundle leaks. Bundles without
  credentials remain the default links.
- Residual risks: a stolen caretaker password releases the keys (the re-entry only
  stops an unattended session); copies on the user's computer are outside the
  system's control; History is not a tamper-proof audit. Key rotation still has to
  update the broker, `Secrets.h` on the board and the stored file together.
- The tool downloads arduino-cli over HTTPS and checks a pinned SHA-256. Cores and
  libraries come from the official Arduino indexes, pinned by version but checked
  only by arduino-cli's own index verification.
