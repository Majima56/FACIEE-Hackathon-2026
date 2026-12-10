#!/usr/bin/env python3
"""Credential-free local IoT API client; standard library only."""
import argparse
import json
import socket

SOCKET = '/run/iot-controller/control.sock'


def request(op, *, socket_path=SOCKET, timeout=45, **fields):
    """One JSON request; return response dict. Transport failures raise exceptions.

    Never automatically retry a command after a timeout: delivery may be unknown.
    """
    data = json.dumps({'op': op, **fields}, ensure_ascii=True, allow_nan=False).encode() + b'\n'
    if len(data) > 8192:
        raise ValueError('Request too large')
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(timeout)
        conn.connect(socket_path)
        conn.sendall(data)
        with conn.makefile('rb') as reader:
            line = reader.readline(8 * 1024 * 1024 + 1)
    if not line.endswith(b'\n') or len(line) > 8 * 1024 * 1024:
        raise RuntimeError('Incomplete or oversized service response')
    return json.loads(line)


def status():
    return request('status')


def snapshot(device=None):
    return request('snapshot', device=device)


def events(after=0, instance=None, limit=32):
    fields = {'after': after, 'limit': limit}
    if instance is not None:
        fields['instance'] = instance
    return request('events', **fields)


def command(device, data):
    return request('command', device=device, data=data)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='op', required=True)
    sub.add_parser('status')
    snap = sub.add_parser('snapshot'); snap.add_argument('device', nargs='?')
    ev = sub.add_parser('events'); ev.add_argument('--after', type=int, default=0)
    ev.add_argument('--instance'); ev.add_argument('--limit', type=int, default=32)
    cmd = sub.add_parser('command'); cmd.add_argument('device'); cmd.add_argument('data', type=json.loads)
    args = vars(p.parse_args()); op = args.pop('op')
    if args.get('instance') is None:
        args.pop('instance', None)
    try:
        result = request(op, **args)
    except (OSError, ValueError, RuntimeError) as exc:
        p.exit(1, f'IoT API request failed: {exc}\n')
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 0 if result.get('ok') else 1


if __name__ == '__main__':
    raise SystemExit(main())
