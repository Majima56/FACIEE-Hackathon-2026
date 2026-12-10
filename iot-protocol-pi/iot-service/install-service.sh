#!/bin/sh
# Run as root with the local account authorized to issue IoT commands.
# Source layout: iot-protocol-pi/{pi/controller.py,iot-service/}.
# Deploy immutable code, provision only the controller credential, enable the unit.
set -eu
umask 077
[ "$(id -u)" = 0 ] || { echo 'Run with sudo' >&2; exit 1; }
[ "$#" = 1 ] || { echo 'Usage: sudo sh install-service.sh LOCAL_USER' >&2; exit 1; }
client=$1
id "$client" >/dev/null
# Resolve paths relative to this script, not the caller's working directory.
service_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
project_dir=$(CDPATH= cd -- "$service_dir/.." && pwd -P)
for f in "$project_dir/pi/controller.py" "$service_dir/iot_service.py" \
    "$service_dir/iot_client.py" "$service_dir/iot-controller.service"; do
    [ -f "$f" ] || { printf 'Missing required source: %s\n' "$f" >&2; exit 1; }
done
# Fail before creating accounts or services if the broker credential is invalid.
key=$(awk -F: '$1=="test-controller" {print $2; n++} END {if(n!=1) exit 1}' /etc/mosquitto/iot/psk)
case "$key" in ''|*[!0-9a-fA-F]*) echo 'Invalid controller PSK' >&2; exit 1;; esac
[ "$((${#key} % 2))" = 0 ] || { echo 'Odd-length controller PSK' >&2; exit 1; }
getent group iot-clients >/dev/null || groupadd --system iot-clients
if ! id iot-controller >/dev/null 2>&1; then
    useradd --system --gid iot-clients --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin iot-controller
fi
usermod -aG iot-clients "$client"
install -d -o root -g root -m 0755 /usr/local/lib/iot-controller
install -o root -g root -m 0644 "$project_dir/pi/controller.py" \
    "$service_dir/iot_service.py" "$service_dir/iot_client.py" /usr/local/lib/iot-controller/
install -d -o root -g root -m 0700 /etc/iot-controller
# printf is a shell builtin; the key never appears in an external command's argv.
tmp=$(mktemp /etc/iot-controller/.psk.XXXXXX)
trap 'rm -f "$tmp"' EXIT HUP INT TERM
printf '%s\n' "$key" > "$tmp"
unset key
chmod 0600 "$tmp"
mv -f "$tmp" /etc/iot-controller/psk
install -o root -g root -m 0644 "$service_dir/iot-controller.service" /etc/systemd/system/iot-controller.service
systemctl daemon-reload
systemctl enable iot-controller.service
systemctl restart iot-controller.service
printf '\nInstalled. Re-login or use newgrp iot-clients to obtain socket access.\n'
