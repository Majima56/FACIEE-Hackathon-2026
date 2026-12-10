# Persistent IoT controller (DietPi)

## Install

Extract the add-on directly into `~/Hackathon/2026/iot-protocol-pi/`, beside the already-tested `controller.py` and `test_protocol.py`. The add-on does not replace either file. Run from that directory:

```sh
sudo sh install-service.sh dietpi
newgrp iot-clients
python3 test_service.py
```

The final command runs three hardware smoke checks using the existing diagnostic sketch: broker connection, cached telemetry and a nonce command/echo. It makes no broker configuration changes and does not take over a device identity. Once real firmware replaces the demo sketch, the diagnostic payload expectations will need to change. Re-login to inherit the new group in other shells. An alternative for a one-off check is `sudo -u dietpi python3 test_service.py` (not `sudo python3` as root).

The installer requires root and an existing local account (`dietpi`). It creates the system user `iot-controller` and group `iot-clients`, adds the chosen account to the group, copies the service code and original MQTT binding into root-owned `/usr/local/lib/iot-controller/`, copies only the existing `test-controller` hexadecimal PSK into `/etc/iot-controller/psk` (root-only 0600), and installs/enables `/etc/systemd/system/iot-controller.service`. systemd passes the credential through `LoadCredential`, not argv or environment values. No new key, firewall rule, broker listener or Arduino upload is required. Re-run the installer to deploy source updates or refresh the copied credential after a broker key rotation. It restarts only the controller service. This does not move your source repository to a system directory.

The service starts at boot, connects to local Mosquitto with the existing controller identity, subscribes to device topics and reconnects with 1–16 second exponential backoff if the connection fails. systemd restarts it on exit. It runs without root privileges, with restricted filesystem access and an IP restriction to localhost (subject to kernel/systemd support). No TCP API listener is created. The Unix socket is `/run/iot-controller/control.sock` (0660, directory 0750); only root and authorized group members can use it. The group is trusted: any member may send commands to all devices permitted by the controller ACL. A web backend must enforce its own user authorization before calling this API. Do not expose the socket directly to untrusted clients.

## Usage

From the source directory:

```sh
python3 iot_client.py status
python3 iot_client.py snapshot esp8266-01
python3 iot_client.py events --after 0
python3 iot_client.py command esp8266-01 '{"test":"hello"}'
```

`status.connected` means the gateway is connected to the broker, not that every device is online. `snapshot` contains latest telemetry/state/status/capabilities per device; events are read through `events`. Record `received_at` is Unix time in seconds when the gateway received the record; `session` identifies its broker session; `retained` indicates broker-retained delivery. Values may be stale even while the broker is connected. Payload is a UTF-8 string (`payload`), or Base64 (`payload_b64`) for non-UTF-8 data. Payloads above 4096 bytes are truncated and flagged. Event history retains 256 records, snapshots retain up to 256 device/topic pairs, all in RAM. No history survives daemon reboot. `instance` changes each daemon start; use it and `next_after` to resume event reads, and handle `reset`/`gap` by refreshing snapshots. No commands are queued while offline or replayed after failure.

For integration, put the credential-free `iot_client.py` in your backend source tree, or add the source directory to its Python module search path. Example:

```python
import iot_client as iot

state = iot.snapshot('esp8266-01')
result = iot.command('esp8266-01', {'test': 'hello'})
if not result['ok']:
    print(result)
```

An accepted command only confirms broker acknowledgement (QoS 1, MQTT 3.1.1); it does not prove execution or even delivery to a device. Match a device event or state update with an application-level command ID if execution confirmation is necessary. A transport exception or `delivery: unknown` means the outcome is uncertain; do not blindly retry non-idempotent commands. Application safety and authorization remain outside this transport. Each IPC call is one newline-terminated JSON object followed by one newline-terminated JSON response. No streaming, HTTP or browser endpoint is provided.

A single thread owns MQTT and serves short local requests sequentially. This avoids concurrency issues in the existing controller binding. Broker connection/subscription and publication can block local API requests for several seconds; the client timeout defaults to 45 seconds. Designed for modest local IoT traffic, not high-rate streaming or untrusted clients. Cache and event history are bounded and non-durable.

## Administration

```sh
systemctl status iot-controller --no-pager
sudo journalctl -u iot-controller -n 40 --no-pager
sudo systemctl restart iot-controller
```

The existing six-test suite uses the same `test-controller` MQTT identity. Do not run it while the service is active, or it will cause duplicate-client disconnects. Only if you need to repeat the old disruptive suite, stop the service first and start it again afterward:

```sh
sudo systemctl stop iot-controller
sudo python3 ~/Hackathon/2026/iot-protocol-pi/test_protocol.py
sudo systemctl start iot-controller
```

To disable the service without deleting source or credentials:

```sh
sudo systemctl disable --now iot-controller
```

Local validation: `python3 test_local.py` (uses simulated MQTT and a real local Unix socket), Python compilation, and shell syntax checks. The installer, systemd sandbox and actual libmosquitto runtime have not been executed on the target Pi by the author. Existing controller binding is unchanged. The two exposed development credentials must still be rotated before final deployment; re-run the installer if the controller credential changes.
