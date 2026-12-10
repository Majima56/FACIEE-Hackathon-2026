# RC1 integration contract (draft, 2026-12-10)

## Status and provenance

Integration of `v0.5a` (`bcabae6`) and `main` (`f40f9c7`) from the supplied Git
bundle. Both parent histories are retained; no remote refs, paired hardware,
prepared model assets, kiosk service, firewall or OS were changed. This is an
integration draft, not a tested release tag. The original contest source files
and earlier design decisions remain in the repository. Decisions D40–D43 below
are proposed reconciliation choices, not independently user-approved changes.

## Current contracts

| Area | Adopted implementation |
| --- | --- |
| Runtime and firmware | v0.5a composition root, canonical `SmartHome/` paths, existing IoT service, management jobs, freshness, policies and blocked physical actions |
| Authentication | v0.5a canonical admin configuration + SQLite registry; main's access gate, opaque browser sessions and Basic fallback adapted to that identity system |
| Setup | Existing CLI; optional explicit local browser bootstrap, no overwrite, no hardware workers |
| History | main's SQLite history, query API, paging; integrated observer lifecycle, sample/replay handling and policy/action records |
| UI | v0.5a shared shell, both modern and Dillo-compatible views, main history and login content adapted to the shell |
| Git | Keep both histories, remove tracked Python bytecode, ignore generated files/private provisioning, preserve deleted legacy source paths |

### Access model

| Capability | Anonymous | Resident card + PIN | Administrator card + PIN | Admin password |
| --- | --- | --- | --- | --- |
| Real dashboard, System, history, read API | No | Yes | Yes | Yes |
| Resident console and own PIN | No | Yes | Yes | No (separate card needed) |
| Logical alarm / door request | No | Yes | Yes | Yes (management) |
| Experimental gas reset | No | No | Yes | Yes |
| Registry, device configuration, firmware source | No | No | No | Yes |

Card UIDs alone never authenticate. Local means loopback HTTP host and peer, or
an SSH tunnel to loopback. Resident login uses a fresh ordinary registered scan
within 60 seconds plus 6–12 digit PIN; an enrollment or recovery snapshot cannot
satisfy that requirement. Browser session TTL: administrator 60 minutes, resident
15 minutes. Native Basic fallback is retained for Dillo; browser credential
caching is an unresolved operational concern. Remote administrator access needs
actual HTTPS or SSH forwarding. No general remote resident password/PIN method
has been added; this is a conservative choice pending team review. The anonymous
exception is explicitly synthetic local demo with no management config. Real data
fails closed without configuration; `--demo` cannot use the real registry.

### Persistence

Management config/SQLite from v0.5a remain the authoritative administrator, card,
confirmed sampling, corrections and logical alarm/gas state store. Main's
`setup.json` and `--setup-path` are not used; no automatic migration was attempted.
A main-only installation should explicitly initialize the canonical admin file and
re-enroll cards. Preserve existing v0.5a config/DB together; no migration is needed
for that schema. Keep history separate from the management database.

History defaults to `$XDG_STATE_HOME/hearth/history.db`, otherwise
`~/.local/state/hearth/history.db`. Use `--history-path` or `--no-history`.
Existing history rows remain readable if the database and directory are private.
Target retention is 10,000 rows, pruned each 256 writes (temporary excess possible).
A row cap is not a guaranteed duration or disk-space quota. Runtime records gas/DHT
at most once per minute per kind, plus DHT error transitions, and records live
change events, link transitions, vision onset/clear/error, policy transitions and
recorded/blocked/denied action outcomes. Cached snapshot records are excluded;
periodic sample uptime is deduplicated and invalid/old readings do not count as
fresh. Timestamp is the logging time in UTC, not an exact device acquisition time.
Demo history is disabled. SQLite writes are synchronous/best-effort and errors are
isolated; latency, SD wear and sustained workload need target benchmarking.
History is not an immutable security audit, has no at-rest encryption, and does
not include auth/registry audit events, raw UIDs, credentials or camera frames.

## Run (manual, not service installation)

Use the prepared interpreter from the application root. If no canonical config
exists, initialize it once:

```fish
py-ml main.py --init-management ~/.config/faciee-demo/management.json
```

Alternative browser setup:

```fish
py-ml main.py --setup-web ~/.config/faciee-demo/management.json
```

Open `http://127.0.0.1:5000/`, enter the terminal-issued setup code and new admin
password; stop setup with Ctrl+C once complete. It must not be exposed remotely.
Use the existing config if already initialized. Start the integrated application:

```fish
py-ml main.py --iot-device --management-config ~/.config/faciee-demo/management.json
```

Add `--vision` only when the existing shared models/camera are ready; do not
upgrade the prepared AI stack. For a synthetic local smoke test:

```fish
py-ml main.py --demo
```

## Verification and release gates

- Completed in isolated Linux environment: state (11), household (8), history
  (19), and host g++ application sketch simulation (1) passed, 39 tests total.
- Full suite not executed: Flask, Werkzeug, pyserial and blinker unavailable in
  this environment; fetching dependencies failed. Run the entire regression suite
  with `python -m unittest discover -s tests -v` in an existing compatible
  development environment before accepting the merge.
- Review D40–D43 (including remote credential choice, administrator/card split,
  one-hour/15-minute cookie TTL, setup process and telemetry retention). Review
  `.gitignore` against the user's pre-existing untracked version; it was not in
  the uploaded Git bundle. Confirm that rejecting public real data and synthetic
  demo with management is acceptable.
- Test real Dillo login, form and logout behavior; modern login, remote plaintext
  denial, TLS/SSH, resident and administrator permission boundaries, fresh-card
  replay rejection, session expiry/revocation, origin/CSRF checks and first-run
  setup. Remote publication method still undecided; do not expose publicly.
- Validate actual Arduino AVR build/upload and existing pairing on target; physical
  PIR pin/voltage, DHT/MQ-2/relay/RFID behavior, safe outputs, sampling restore and
  reconnect; do not infer physical wiring or enable unsupported actuators.
- Validate combined native vision, camera orientation, Pi 4 CPU/RAM, SD writes,
  data retention, storage failure, reboot and accessibility of controls. Fall/gas
  rules are experimental, not certified safety mechanisms.
- No physical actuator mapping, siren/door/cutoff, external notifications, final
  service deployment, public publication, release version/tag, or comprehensive
  audit log is established by this draft.
