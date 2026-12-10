#!/usr/bin/env python3
"""Non-disruptive service smoke test for the existing diagnostic Arduino sketch.
Run as an authorized local user. Do not run with an actuator application that
interprets diagnostic commands as actions. No MQTT credentials or takeovers.
"""
import secrets
import time
from iot_client import status, snapshot, events, command

DEVICE = 'esp8266-01'


def until(fn, timeout, description):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = fn()
        if value:
            return value
        time.sleep(0.5)
    raise TimeoutError(description)


def main():
    until(lambda: (s if (s := status()).get('connected') else None), 40, 'MQTT not connected')
    print('PASS service API and MQTT session', flush=True)
    def telemetry():
        s = snapshot(DEVICE)
        return s.get('connected') and any(r['kind'] == 'telemetry' and r['session'] == s['session']
            and not r['retained'] and r.get('payload') == '{"demo":true}' for r in s['records'])
    until(telemetry, 45, 'Diagnostic telemetry missing')
    print('PASS cached device telemetry', flush=True)
    s = status(); cursor, instance = s['last_seq'], s['instance']
    token = 'service-' + secrets.token_hex(12)
    result = command(DEVICE, {'test': token})
    if not result.get('broker_acknowledged'):
        raise RuntimeError('Command not acknowledged: ' + str(result))
    def echo():
        nonlocal cursor
        page = events(cursor, instance)
        if page['reset'] or page['gap']:
            raise RuntimeError('Service restarted or event history lost')
        cursor = page['next_after']
        return any(r['topic'] == f'iot/{DEVICE}/event' and not r['retained']
                   and r.get('payload') == '{"test":"'+token+'"}' for r in page['records'])
    until(echo, 20, 'Device did not echo command')
    print('PASS command through service and matching device event', flush=True)
    print('3/3 tests passed', flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('FAIL:', exc, flush=True)
        raise SystemExit(1)
