# Local touchscreen kiosk

**Status:** infrastructure verified and accepted, application integration pending. **Evidence date:** 2026-12-09 (H5). Target: Raspberry Pi 4 / 4 GB, DietPi / Debian 13 ARM64, 7-inch DSI touchscreen. This is a reconstruction of user-reported command output and agreed configuration, not a fresh inspection or automated installer.

## 1. Selected design and frontend contract

Dillo 3.0.5 renders the local frontend using FLTK on rootless Xorg, with Matchbox as the window manager. No full desktop environment, compositor or display manager. PAM/logind establishes the physical seat and grants device access. The persistent service starts automatically and currently displays `about:blank`.

The original shared-page decision is refined to two presentations sharing one backend, state and authorization/control logic (D17). The remote frontend can use modern HTML/CSS/JS; the local frontend must work in Dillo. The final backend framework, application URL, port and remote publication method are not selected. `/local/` and `/` were illustrative routes, not established interfaces. The existing diagnostic HTTP server on 8765 is not the final frontend.

Local UI requirements and development guidance:

- Use server-rendered basic HTML/CSS, hyperlinks and ordinary GET/POST forms. Test actual support in installed Dillo; avoid JS, AJAX, WebSockets, Flexbox/Grid and live video. Do not depend on CSS features that have not been tested in this engine. Large touch targets, readable text and clear status/feedback are useful; verify at actual display resolution and with touch. Accessibility requirements for particular disability scenarios remain open.
- Share validation, authorization, state and actuator logic with the remote UI. Rendering reads cached sensor/vision results rather than starting acquisition or inference on demand. Distinguish stale or invalid readings; do not make a displayed status the sole safety mechanism.
- A 1 Hz dashboard update was discussed and additional synthetic benchmarking deferred. Installed Dillo has no native timed HTML meta refresh; an external reload mechanism was discussed, not implemented. Do not start a new browser process each second. Avoid refreshing configuration/forms during interaction; consider event-driven updates or a lightweight timer when implementing the mechanism. Exact refresh mechanism and cadence remain open. No live camera preview requirement.
- Cookies were disabled in observed Dillo startup logs. Test login/session behavior before choosing an authentication mechanism. Local access is not automatically trusted. Do not pass credentials in URL query strings or use GET for actuator state changes. Browser fullscreen mode is not a security boundary.

## 2. Installed software

Observed package versions on the target:

| Package | Version | Role |
| --- | --- | --- |
| dillo | 3.0.5-7.1 | Minimal graphical browser |
| xserver-xorg-core | 2:21.1.16-1.3+rpt1+deb13u4 | X server |
| xserver-xorg-input-libinput | 1.5.0-1 | Input handling |
| xinit | 1.4.2-1+b2 | Graphical session startup |
| matchbox-window-manager | 1.2.2+git20200512-2 | Window management |
| fonts-dejavu-core | 2.37-8 | Fonts |
| sysstat | 12.7.5-2+b2 | Benchmarking only |
| libpam-systemd | 257.13-1~deb13u1 | PAM/logind integration, already installed |
| Dropbear (binary version) | 2025.89 | SSH server, already installed |

Observed kernel: `6.18.65+rpt-rpi-v8`, aarch64, 4 CPU cores. Versions are evidence, not dependency pins. No broad upgrade required.

### Recreate on a compatible DietPi installation

The following is a manual reproduction procedure for an administrator, not an instruction to reconfigure the already working target. Inspect existing files, account IDs, display sessions and firewall/SSH access before applying changes. Preserve recovery access and do not overwrite unrelated configuration.

```sh
sudo apt install --no-install-recommends \
    dillo xserver-xorg-core xserver-xorg-input-libinput \
    xinit matchbox-window-manager fonts-dejavu-core
```

`xauth` is pulled in by `xinit` on the observed distribution. `systemd-logind` and `libpam-systemd` were already available. `x11-xserver-utils` (xrandr/xset) is optional for future display configuration; installation not confirmed. `sysstat` was installed for benchmarking, not needed at runtime. Disable its automatic collection if not wanted (this was recommended, execution not recorded); manual `pidstat` and `mpstat` still work:

```sh
sudo systemctl disable --now sysstat.service sysstat-collect.timer \
    sysstat-rotate.timer sysstat-summary.timer
```

`iptables` was temporarily installed during diagnostics but is redundant for native nftables. Removal was recommended; execution is not established. Do not install it for this setup or assume it has been purged. `smem` is not necessary; PSS was read directly from `/proc`.

## 3. Account and graphical session

Verified account: `kiosk`, UID/GID 1001, no supplementary groups, home `/home/kiosk` (0700, owned by kiosk), shell `/bin/bash`, password locked (`passwd -S` reports L), no sudo permission. Keep it separate from application workers and administrative accounts. The observed UID is used in the firewall; verify it on a fresh install rather than assuming it.

For a new installation only, an illustrative equivalent account creation procedure (not the recovered original creation command):

```sh
sudo useradd --create-home --user-group --shell /bin/bash kiosk
sudo chmod 700 /home/kiosk
sudo passwd -l kiosk
id kiosk
sudo passwd -S kiosk
sudo -l -U kiosk
```

Verify the account is not a member of sudo or device-access groups. Logind handles the necessary seat access; no root Xorg or arbitrary device chmod is required.

### Session script

File: `/usr/local/bin/kiosk-session`, root:root, 0755. Installed contents reconstructed from the successful instructions and process listing:

```sh
#!/bin/sh

# Start the window manager.
matchbox-window-manager &

# Replace the session shell with the browser.
exec dillo -f about:blank
```

`-f` hides browser chrome; Matchbox handles window sizing. The script starts a background window manager and replaces itself with Dillo, which acts as the X session client. It inherits `DISPLAY` and X11 authentication from `startx`. No arguments, root privileges or network service are required; the browser exits when the session is terminated. Change the URL only after the actual local application endpoint is agreed and implemented.

```sh
sudo chown root:root /usr/local/bin/kiosk-session
sudo chmod 755 /usr/local/bin/kiosk-session
```

### Persistent unit

File: `/etc/systemd/system/kiosk.service`. Reconstructed from the installed instructions and user-reported service tests; exact file contents were not independently reread. The known working unit is:

```ini
[Unit]
Description=Local touchscreen web interface
After=systemd-logind.service systemd-user-sessions.service
Requires=systemd-logind.service
Conflicts=getty@tty8.service

[Service]
Type=simple
User=kiosk
Group=kiosk
WorkingDirectory=/home/kiosk

PAMName=login
Environment=XDG_SESSION_TYPE=x11
UnsetEnvironment=TERM

TTYPath=/dev/tty8
StandardInput=tty
StandardOutput=journal
StandardError=journal

ExecStartPre=+/usr/bin/chvt 8
ExecStart=/usr/bin/startx /usr/local/bin/kiosk-session -- :0 vt8 -keeptty -nolisten tcp
ExecStop=-+/usr/bin/loginctl terminate-user kiosk

Restart=always
RestartSec=5s
TimeoutStopSec=15s

[Install]
WantedBy=multi-user.target
```

- `PAMName=login`, TTYPath and StandardInput establish the physical seat session; Xorg gets logind-managed device access. `vt8` explicitly selects the console, `-keeptty` retains the controlling terminal, `-nolisten tcp` disables X11 TCP listening. Display is `:0`.
- `ExecStartPre` switches the display to VT8; the `+` prefix gives this command (and the stop helper) administrative privileges only. The graphical processes remain `kiosk`. The conflict avoids a getty competing for VT8.
- `ExecStop` terminates all sessions/processes of this dedicated user, including those outside the original service cgroup; `-` ignores an error from that helper. Do not put unrelated jobs under `kiosk`. Restart delay is 5 seconds; stop timeout 15 seconds. Automatic restart applies to session exits, except explicit systemd stops.
- No display power settings or refresh helper are configured. The unit does not explicitly order startup after nftables or the future backend; revisit dependency/readiness policy before production use.

Validate/start/enable only when recreating or changing the service:

```sh
sudo systemd-analyze verify /etc/systemd/system/kiosk.service
sudo systemctl daemon-reload
sudo systemctl start kiosk.service
sudo systemctl enable kiosk.service
```

Service administration:

```sh
systemctl status kiosk.service --no-pager
systemctl is-enabled kiosk.service
loginctl list-sessions
ps -u kiosk -o pid,ppid,stat,comm,args --forest
sudo journalctl -b -u kiosk.service --no-pager
sudo journalctl -b _UID=1001 --no-pager
sudo systemctl restart kiosk.service
```

To stop and return to the console:

```sh
sudo systemctl stop kiosk.service
sudo chvt 1
```

To prevent launch on future boots, use `sudo systemctl disable kiosk.service`. Do not stop or disable SSH or the firewall as a kiosk troubleshooting step.

### Known startup/shutdown behavior

- An SSH shell alone cannot start rootless Xorg: original `startx` failed `parse_vt_settings: Cannot open /dev/tty0 (Permission denied)`. The PAM/logind seat on tty8 resolved this. Do not work around it by granting broad privileges.
- Inline `startx /bin/sh -c 'matchbox-window-manager & exec dillo ...'` resulted in Matchbox only; likely argument splitting, not independently confirmed. The dedicated script fixed it. Avoid restoring the inline command.
- `systemctl status` can show only `startx` or `Tasks: 0` because PAM/logind places processes in a session scope. Use `ps -u kiosk`, `loginctl list-sessions` and UID-filtered journal to verify the actual process tree. `Type=simple` active status alone is not readiness. Final verification showed Xorg, Dillo and Matchbox all running, zero automatic restarts, registered seat0/tty8 session.
- Explicit stop/restart can log `xinit: unexpected signal 15` and exit status 1 even though Xorg shuts down successfully; accepted cosmetic issue. Do not blanket-mask exit code 1, which could conceal real startup failures. Temporary service once took a long time to stop. Persistent stop/restart commands returned in 0.058/0.289 s in one test; first stop occurred after an empty process listing, so these are command timings, not guaranteed full graphical lifecycle latency. Later logs confirmed successful graphical launch after restart.
- Dillo missing user config/font warnings were nonfatal (system defaults used); cookie handling requires design attention. User confirmed blank browser and touch cursor movement after reboot. Actual application rendering and form usability not yet verified.

## 4. Network and SSH security

The existing native nftables service is enabled. Keep its input and forward chains intact (inbound default drop with approved ZeroTier traffic; forward default drop). Existing output policy accept now has the following rule in `/etc/nftables.conf` within `table inet filter`, `chain output`:

```nftables
meta skuid 1001 oifname != "lo" counter reject
```

This applies to sockets owned by UID 1001, for IPv4 and IPv6, not all other users. It allows packets routed through loopback and rejects other output. The current rule is not a strict destination/port allowlist and is not a comprehensive sandbox; see Security.md. It adds no userspace background service.

When recreating, back up configuration, verify the UID, add only this rule (do not duplicate it), validate the complete existing file including its original `flush ruleset`, then reload. Preserve SSH access:

```sh
sudo cp -a /etc/nftables.conf /etc/nftables.conf.bak
# Edit the existing output chain; preserve the remaining rules.
sudo nft -c -f /etc/nftables.conf
sudo systemctl reload nftables
sudo nft list chain inet filter output
```

Verified IPv4 tests, on Pi:

```sh
sudo -u kiosk python3 -c 'import socket; socket.create_connection(("1.1.1.1", 80), 3)'
python3 -c 'import socket; socket.create_connection(("1.1.1.1", 80), 3)'
sudo -u kiosk python3 -c 'import urllib.request; print(urllib.request.urlopen("http://127.0.0.1:8765", timeout=3).status)'
```

Observed: first refused, second connected, third HTTP 200. Counter increased to 1 packet/60 bytes. Port 8765 was already occupied by the diagnostic status service, bound to `0.0.0.0`; test 8080 failed because no listener was present. Do not start a conflicting temporary HTTP server. Explicit IPv6 negative test and firewall rule check after reboot remain to be recorded.

Dropbear's observed binary supports `-G`. The `ssh-access` group was created and dietpi added; kiosk has no membership. `/etc/default/dropbear` now contains:

```sh
DROPBEAR_EXTRA_ARGS="-s -w -G ssh-access"
```

`-s` disables passwords, `-w` denies root, `-G` limits login to group members. On fresh setup only (verify current administrators and existing group first):

```sh
sudo groupadd ssh-access
sudo usermod -aG ssh-access dietpi
getent group ssh-access
id kiosk
sudo cp -a /etc/default/dropbear /etc/default/dropbear.bak
# Edit DROPBEAR_EXTRA_ARGS, preserving other necessary existing settings.
sudo systemctl restart dropbear
```

Keep an authenticated SSH session open until a new connection succeeds; service `KillMode=process` preserved prior sessions during the tested restart. Restore the backup and restart if necessary. New dietpi key login succeeded and kiosk key login was denied. Main Dropbear process included all three restrictions. Do not add kiosk to the group. Network details/key paths are intentionally omitted.

## 5. Benchmark evidence and accepted overhead

Measured on the Pi 4 with the graphical processes then running under dietpi, before moving the same stack to the dedicated account. CPU normalized to all four cores (`pidstat -I`, use `%CPU`, not raw `%usr` + `%system`); system-wide usage from `mpstat`. Static test page contained a basic styled smart-home table, simulated readings, ordinary buttons and a link, loaded via `file://`. No active inference or real HTTP refresh workload was included.

| Metric | Observed | Scope |
| --- | ---: | --- |
| Baseline system busy | ~1.00% | 11 one-second samples, includes I/O wait |
| System busy with blank Dillo | 0.74% | 30 s average, 99.26% idle |
| Blank-page idle graphical CPU | 0.00% | 9 completed one-second samples |
| Static HTML idle graphical CPU | 0.00% | 7 completed samples |
| Interactive average graphical CPU | 0.79% | 7 samples, including 2 idle intervals |
| Interactive peak graphical CPU | 1.55% | Highest sum of same-interval normalized process CPU |
| Combined graphical PSS | 99.45 MiB | One static-page snapshot |

| Process | Interactive average CPU | PSS (MiB) |
| --- | ---: | ---: |
| Xorg | 0.65% | 86.26 |
| Matchbox | 0.00% | 6.43 |
| xinit | 0.00% | 0.46 |
| Dillo | 0.14% | 5.92 |
| dpid | 0.00% | 0.21 |
| file.dpi | 0.00% | 0.18 |
| Total | 0.79% | 99.45 (unrounded total from command) |

PSS excludes PAM, systemd user manager, other services and graphics/kernel allocations not represented in these process mappings. Component rounding can produce a 0.01 MiB difference. Zero reported CPU is below sampling resolution, not proof of zero work forever. The baseline and blank-page system averages are within ordinary variability; no measured idle increase. Cog had been reported at 25% typical and 40–50% peak but was not measured with an established equivalent page or normalization; no controlled speedup factor can be claimed.

Reproduce if needed (not required before starting interface work):

```sh
mpstat 1 30 | tail -n 1
pidstat -u -I -p ALL -C 'dillo|dpi|Xorg|matchbox|xinit' 1 30
```

For memory, identify current PIDs (do not reuse old benchmark IDs), then read PSS directly. Bash example, with current graphical processes only; review matches before running:

```bash
pgrep -u kiosk -a '^(Xorg|xinit|matchbox-window|dillo|dpid|.*\.dpi)$'
for pid in $(pgrep -u kiosk '^(Xorg|xinit|matchbox-window|dillo|dpid|.*\.dpi)$'); do
    sudo awk -v pid="$pid" '/^Pss:/ {print pid, $2}' "/proc/$pid/smaps_rollup"
done | awk '{printf "PID %-8s %8.2f MiB\n", $1, $2/1024; total+=$2} END {printf "TOTAL %8.2f MiB\n", total/1024}'
```

The command enumerates the currently running kiosk graphics processes, reads their `smaps_rollup` PSS in KiB, prints per-process and combined MiB, and makes no configuration changes. Process exit during sampling can cause a missing entry; check diagnostics. This dynamic-PID command is a documentation convenience, not a separately executed test. Original measurement selected the six known PIDs explicitly.

The user accepted the current overhead. The proposed 50 MiB PSS budget was exceeded but not enforced. Further graphics optimization and synthetic repeated-update tests are deferred; measure actual integration only if needed. No claim is made about refresh throughput or concurrent ML performance.

## 6. Handoff and deferred work

Completed: lightweight stack installation, benchmarks accepted, dedicated user, persistent enabled service, rootless seat, local HTTP connectivity, external IPv4 rejection, SSH allowlist and positive/negative SSH checks, user-confirmed blank Dillo on boot and touch input.

Pending for application implementation:

- Validate the source scaffold described below on target; settle the deployed URL/port and authentication/authorization. Replace `about:blank` with the selected endpoint when ready. Automatic Dillo refresh remains open; test forms, touch targets, input handling, accessibility and status changes on target.
- Preserve security controls; validate app access paths and test behavior with camera/sensor workloads when relevant. Confirm firewall/SSH persistence and IPv6 negative path when doing broader security verification.

Explicitly deferred: display blanking and power management (leave defaults); synthetic refresh benchmark; further graphics memory optimization; cosmetic shutdown exit status; port-specific loopback filtering until application endpoint exists. Do not treat these as tasks to implement automatically during UI development.

## UI source handoff — 2026-12-09

A Dillo-selected basic view now exists in `Interfata/templates/basic.html`, sharing
the Flask backend/cache with the modern dashboard. The development entrypoint is
root `main.py`, default `127.0.0.1:5000`, with `/?view=basic` as an explicit preview
URL. It uses basic external CSS, tables and an ordinary GET refresh form. The
page identifies itself as a snapshot; there is no JavaScript or native timed
refresh assumption. No application URL has been installed in `kiosk-session`.

Physical Dillo 3.0.5 layout, actual touchscreen readability, touch refresh,
concurrent CPU/RAM load and access controls still need target verification. A
Chromium render with JavaScript disabled is not proof of Dillo compatibility.
Keep the existing accepted infrastructure and deferred settings intact. Run and
integration details are in [Interfata/README.md](../Interfata/README.md).

## Demo scope clarification — 2026-12-10

The user clarified that the current page lives at
`~/Hackathon/2026/scripts/demo/` and is a manually run example for inspiration,
not the final implementation. It will not be installed as a persistent systemd
unit in its current state. Shared models remain at `~/Hackathon/2026/models/`.
The previously prepared demo backend unit, kiosk ordering drop-in, replacement
session script and systemd readiness code were withdrawn from the working tree.
No target service was installed or changed by the agent.

The accepted `kiosk.service` and isolation controls above remain the baseline.
The last user-pasted unit matched that baseline; the pasted session script had
Matchbox startup but no Dillo exec line. Its current live contents have not been
independently inspected. The eventual application URL and backend boot lifecycle
remain future implementation work, not decisions established by this demo.
While the demo is running manually, its Dillo-compatible view can be inspected
at `http://127.0.0.1:5000/?view=basic`; that is a demo URL, not a selected final
boot endpoint. Basic-view refresh remains manual, and no display/power/security
settings were changed. See Interfata/README.md and ai/README.md for demo usage.

## Hearth-Berry kiosk theme — 2026-12-11 (not yet seen on the Pi)

`Interfata/static/basic.css` was restyled for the 800×480 touchscreen (assumed:
official 7-inch DSI resolution) with warm colours, larger navigation and refresh
targets, layout tables and DejaVu glyph decoration. It was checked only in
headless Chromium at 800×480 on the workstation; Dillo 3.0.5 may ignore some
properties (for example `line-height` or styling of form controls). Verify on the
Pi before relying on it; the kiosk URL and service were not changed.
