#!/usr/bin/env python3
"""Exercise the real Unix-socket API with a simulated MQTT controller."""
from collections import deque
from pathlib import Path
import tempfile
import threading
import time
import unittest
from iot_service import Gateway, serve
from iot_client import request


class FakeController:
    def __init__(self, psk):
        self.messages = deque()
        self.fail = False
        self.subscribed = False
        self.closed = False
    def subscribe_devices(self):
        self.subscribed = True
        self.messages.append(('iot/esp8266-01/telemetry', b'{"demo":true}', False))
    def poll(self, timeout):
        if self.fail:
            raise RuntimeError('simulated outage')
    def command(self, device, data):
        import json
        self.messages.append((f'iot/{device}/event', json.dumps(data, separators=(',', ':')).encode(), False))
    def close(self):
        self.closed = True


class ServiceTest(unittest.TestCase):
    def test_gateway(self):
        g = Gateway('00', FakeController)
        g.tick()
        self.assertTrue(g.mqtt.subscribed)
        old = g.mqtt
        self.assertEqual(g.handle({'op':'snapshot'})['records'][0]['payload'], '{"demo":true}')
        self.assertTrue(g.handle({'op':'command','device':'esp8266-01','data':{'test':'x'}})['broker_acknowledged'])
        self.assertEqual(g.handle({'op':'events','after':1})['records'][0]['kind'], 'event')
        for d in ('a/#','a/b','', None):
            with self.assertRaises(ValueError):
                g.handle({'op':'command','device':d,'data':{}})
        with self.assertRaises(ValueError):
            g.handle({'op':'command','device':'a','data':{'x':'z'*384}})
        old.fail = True
        g.tick()
        self.assertTrue(old.closed)
        self.assertFalse(g.handle({'op':'status'})['connected'])
        self.assertEqual(g.handle({'op':'command','device':'a','data':{}})['delivery'], 'not_sent')
        g.retry_at = 0
        g.tick()
        self.assertEqual(g.session, 2)
        self.assertTrue(g.mqtt.subscribed)
        for i in range(270):
            g.mqtt.messages.append(('iot/a/event', b'x', False))
        g.drain()
        page = g.handle({'op':'events','after':0})
        self.assertTrue(page['gap'])
        self.assertEqual(len(page['records']),32)
        self.assertTrue(g.handle({'op':'events','instance':'old'})['reset'])
        g.disconnect()

    def test_socket(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'control.sock'
            g = Gateway('00', FakeController)
            stopped = threading.Event()
            t = threading.Thread(target=serve, args=(g,path,stopped.is_set), daemon=True)
            t.start()
            try:
                for _ in range(100):
                    if path.exists(): break
                    time.sleep(.01)
                self.assertEqual(path.stat().st_mode & 0o777, 0o660)
                self.assertTrue(request('status', socket_path=str(path))['connected'])
                self.assertTrue(request('command', socket_path=str(path), device='esp8266-01',data={'test':'x'})['ok'])
                self.assertEqual(request('events',socket_path=str(path))['records'][-1]['payload'],'{"test":"x"}')
                self.assertFalse(request('command',socket_path=str(path),device='bad/#',data={})['ok'])
                self.assertFalse(request('nonsense',socket_path=str(path))['ok'])
            finally:
                stopped.set(); t.join(3)
            self.assertFalse(t.is_alive())
            self.assertFalse(path.exists())


if __name__ == '__main__': unittest.main(verbosity=2)
