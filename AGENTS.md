# AGENTS.md — Hackathon 2026

## Mission

Build an IoT smart-home system capable of assisting people with disabilities. Cybersecurity, anti-tampering and data-theft prevention are explicit contest priorities. The target is a Raspberry Pi 4 with 4 GB RAM and a 32 GB SD card, working with an Arduino Mega and its peripherals. Do not treat the earlier robotics/ML preparation as the contest brief.

## Read before working

- `docs/Contest.md`: requirements, hardware and scope. Original source files are in `docs/sources/`.
- `docs/Architecture.md`: current architectural direction, boundaries and open interfaces.
- `docs/Design-decisions.md`: confirmed decisions and proposals that are not yet approved.
- `docs/Development.md`: DietPi, Python, SSHFS, recovery and hardware constraints.
- `docs/Security.md`: verified baseline, security requirements and remaining risks.
- `docs/Progress.md`: last known state, blockers and next validation steps.
- `docs/README.md`: source provenance and maintenance rules.

Read only the additional documents relevant to the task. Inspect the actual repository, target environment and existing interfaces before changing them. If documentation conflicts with the original contest brief or verified current hardware state, surface the conflict rather than silently resolving it.

## Working constraints

- Follow the user's chosen approach. Do not redesign subsystems, select frameworks, protocols or deployment models without a request or approval. Clearly distinguish proposals from decisions.
- Keep runtime resource use low. Target Pi 4 / 4 GB, not the Pi 5 preparation board. Avoid unnecessary services, duplicate processes and desktop environments. Benchmark expensive operations on actual target hardware.
- Use one web UI for remote and local interaction. The Pi touchscreen accesses that same interface; no full desktop environment is intended. Remote publication method and local renderer are not yet selected.
- Preserve the system Python installation; use the existing uv-managed Python 3.12 environment for application experiments unless the user chooses otherwise. Check native ARM64 dependencies and package compatibility before changing versions.
- Prefer native, maintainable mechanisms before adding scripts or wrappers. Verify commands, paths and flags; provide Fish-compatible commands when giving workstation shell instructions. Document non-trivial scripts: behavior, inputs/outputs, commands, paths, side effects and assumptions.
- Keep changes narrowly scoped. Do not overwrite unrelated work, run broad upgrades, alter firewall/SSH access, install system services, flash devices or operate physical actuators without appropriate explicit authorization. Avoid destructive actions and preserve a recovery route.
- Do not commit credentials, private keys, tokens, VPN/network identifiers, personal data or raw device images. Use placeholders and local configuration for secrets. Do not confuse VPN reachability with user authorization.
- Treat sensor input as untrusted. Do not implement gas, relay, access-control or other safety-sensitive actions as though the prototype were a certified safety system. Test hardware safely; do not assume electrical pinouts, operating voltages or safe actuator states.
- For accessibility, do not assume a specific disability or interaction mode. Keep the UI usable and avoid making critical operations depend on a single sensory or motor capability; specific accessibility requirements need confirmation.

## Implementation and verification

- State assumptions and inspect existing code before introducing new dependencies. Keep application interfaces documented and avoid fabricating device capabilities.
- Run relevant tests where possible. Clearly report what was tested locally, what was tested on the Pi/Arduino, and what remains untested. Do not present an import test or a proposed command as proof of hardware functionality.
- Keep implementation status in `docs/Progress.md`. Update `docs/Design-decisions.md` for material decisions, and affected architecture/development/security documents as needed. Record date, status, evidence and unresolved issues. Preserve original files in `docs/sources/` unless the user supplies a replacement brief.
- Never record proposed changes as completed or infer that a command suggested in a chat has been executed. If hardware access is unavailable, state that explicitly.

## Current acquisition implementation (2026-12-09)

Preserve the supplied `arduinocode.ino` / `smart_home.py` USB serial contract documented in `docs/Architecture.md`. Arduino acquires data and executes relay commands; future decision logic belongs on the Pi. Use the existing uv environment for pyserial. Treat latest-value RAM state as potentially stale; RFID UID is not authentication. Hardware integration remains unverified. Do not replace the transport, introduce persistence or activate relay automation without user direction.
