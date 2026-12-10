# Hackathon 2026 — project context

Current scope clarification (2026-12-10): the UI at
`~/Hackathon/2026/scripts/demo/` is a manually run example for inspiration, not
the final implementation or a persistent service. Models remain separately at
`~/Hackathon/2026/models/`. The demo-specific boot proposal was withdrawn;
existing kiosk infrastructure is unchanged.

Snapshot reconstructed on **2026-12-09** from the three supplied project files and recoverable ChatGPT project history, with subsequent source work recorded below. Intended to make the project context portable to Codex and other contributors. This documentation does not install software. The repository now includes a dashboard scaffold; see [Interfata/README.md](../Interfata/README.md).

**Current integration draft:** [RC1-integration.md](RC1-integration.md) takes
precedence over historical branch handoffs for the merged source.

## Reading order

| File | Purpose |
| --- | --- |
| `RC1-integration.md` | Current reconciliation choices, usage and release gates |
| `../AGENTS.md` | Repository-level instructions for coding agents |
| `Contest.md` | Official brief as supplied, hardware inventory and scope |
| `Architecture.md` | Current system boundaries and unresolved interface decisions |
| `Design-decisions.md` | Decision register; adopted versus proposed |
| `Development.md` | Preparation, runtime, workstation access and images |
| `Kiosk.md` | Local touchscreen deployment, reproducibility, benchmarks and UI handoff |
| `AI-Libraries-and-Models.md` | Prepared AI stack and developer reference |
| `Security.md` | Contest security goals, baseline and verification gaps |
| `Progress.md` | Last known status and remaining work |
| `sources/` | Unmodified copies of the three supplied source files |

## Sources and confidence

- **S1** — `sources/Contest-objective.txt`: contest objective and cybersecurity focus.
- **S2** — `sources/Contest-hardware.txt`: hardware provided for the contest.
- **S3** — `sources/UI-implementation-choices.txt`: shared web interface direction, with publication method unresolved.
- **H1** — project history, 2026-12-01: initial Pi 4/5 and ML/vision preparation.
- **H2** — project history, 2026-12-07: DietPi network/security, status monitor, remote development and ZeroTier troubleshooting.
- **H3** — project history, 2026-12-08: Python environment, runtime smoke testing, Pi 4 compatibility and backup images (some image commands/output continued on Dec 9).
- **H4** — project history, 2026-12-09: confirmed smart-home brief, Pi 4 deployment, firewall/SSH checks, display, SSHFS and camera environment issues.
- **H5** — project conversation, 2026-12-09: Dillo selection and actual Pi benchmarks, rootless Xorg/Matchbox session, persistent kiosk service, nftables UID isolation, Dropbear group allowlist, successful SSH/local HTTP tests and user-confirmed boot/touch operation. Includes pasted command output; no independent live inspection. H5 supersedes older renderer and single-presentation assumptions, but not the original contest brief or unresolved publication decision.

History is reconstructed from available conversation excerpts and retrieved summaries, not a complete transcript or direct inspection of the live Pi. The original source files have priority for contest scope. Dates indicate evidence dates, not necessarily when software was first installed.

Status vocabulary: **Required** = stated in the brief; **Decided** = accepted direction; **Verified** = a user-reported successful check; **Reported** = historical statement without a complete reproducible record; **Proposed** = not yet accepted or verified; **Open** = unresolved; **Historical** = context not necessarily applicable to the current target. These distinctions matter: a successful preparation test is not a successful final-device test.

## Maintenance

Treat these documents as a version-controlled starting point. Add confirmed decisions and test evidence as work proceeds. Mark superseded decisions explicitly rather than quietly rewriting history. Keep private operational configuration and credentials outside tracked files. No live credentials, device images or model weights are included. Network identifiers and personal workstation paths are intentionally generalized.

## Acquisition update — 2026-12-09

- **S4** — `arduinocode.ino`, supplied Arduino firmware inspected during this update.
- **S5** — `smart_home.py`, supplied Python acquisition module inspected during this update.

These are additional source-code evidence, not replacements for the original contest sources. Source implementation does not establish successful deployment. The archive retains its documentation-only layout; the two code files are referenced by name and are not duplicated here.

## Dashboard source update — 2026-12-09

The UI request added the implementation under `Interfata/`, a root `main.py` and
small `core/` modules. `Arduino to Rasp/smart_home_pi_v2.py` is the actual repository
path used for the supplied Python reader discussed in S5; the source is unchanged.
The original contest sources remain unchanged. Live AI is not implemented;
`core/vision.py` is a typed integration contract with opt-in synthetic demo data.
Local software evidence and unresolved hardware/deployment work are in Progress.md.

## Wireless integration evidence — 2026-12-10

The user supplied `iot-protocol-pi/`, reports its installed Pi service working and
confirms paired Arduino/Pi keys. The interface specification records prior
hardware tests of its diagnostic sketch; those are not tests of the new sensor
application. `Arduino to Rasp/PROTOCOL.md` now documents the actual wireless
application files, not the absent files/commands described by its old handoff.
The new integration has workstation simulation/socket/UI checks only. The original
contest source files, provisioned keys, diagnostic firmware and service are unchanged.

## Requested management source evidence — 2026-12-10

The user asked for a system management UI and selected Administrator/Resident RFID
roles. Source now provides opt-in administration in the existing Flask app with
private registry/correction persistence and an iot-2 sampling-parameter extension.
Recorded tests are workstation simulations/private temporary files only; no real
credential/configuration was created and no paired hardware queried or flashed.
Prior read-only/no-persistence statements remain history for the dashboard-only
version. Development, Security, Architecture and Progress describe the new scope;
Interfata/README.md documents actual startup and recovery behavior.

## Cohesion audit — 2026-12-10

The goal follow-up now records an actual composed runtime/operator workflow,
shared navigation and typed readiness, automatic sampling restoration explicitly
selected by the user, and an authenticated source-only installation aid. The
Arduino source move into SmartHome was observed in the working tree and preserved.
Progress.md contains the requirement-by-requirement audit, local HTTP/IPC/browser
evidence and unresolved physical/behavioral gates. Source improvements do not
supersede the contest brief or prove a completed deployed IoT system.

## Household source follow-up — 2026-12-10

User requested door/alarm/user-console scenarios and wireless software sensors,
choosing card plus PIN. New sensors/policies/actions boundaries and shared worker
orchestration are documented in sensors processed/README.md and Architecture.
Security/Design-decisions describe authentication, persistence and blocked
physical outputs. Progress records the composed simulated workflow, browser
checks and actual AVR compile with dummy credentials. No paired hardware test
or physical lock/siren mapping is inferred from this source evidence.
