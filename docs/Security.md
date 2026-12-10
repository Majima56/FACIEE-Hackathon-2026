# Security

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

## Operator auth boundary — 2026-12-10 (workstation implementation)

New access gate (D31): after first-run `/setup`, all routes require a session —
PIN sign-in from anywhere, RFID card sign-in only from loopback, native Basic Auth
as the Dillo fallback. The setup record (`~/.config/hearth/setup.json`, 0600)
stores a scrypt PIN hash and an HMAC-SHA256 card fingerprint under a random
per-install pepper; raw UID/PIN never hit disk, logs or `/api/state`. Sessions are
in-memory scoped tokens in an HttpOnly cookie (8 h); restart ends them. Failure
limiter: 10 failures / 5 min in-process → 429 (restart resets it; it bounds but
does not stop distributed guessing). This deliberately revises "RFID UID is not
authentication" for the *local physical* path only, with mitigations: hashed
storage, loopback-only card sessions, PIN as the remote credential. RC522 cloning
and reader-protocol risks remain unverified; card loss = delete record and re-run
setup. Dillo cookie support is config-dependent (`~/.dillo/dillorc`) and untested
on target; if left disabled, the kiosk uses Basic Auth (PIN). Transport for remote
access remains a publication prerequisite (TLS or VPN-only). Not yet executed on
the Pi.
