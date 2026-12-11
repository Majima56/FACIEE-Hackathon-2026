"""Webhook and e-mail notifications with fake senders; no network access."""
from datetime import datetime, timezone
import json
import threading
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

import core.notifications as notifications
from core.notifications import Notifier, notification_settings, post_webhook, public_settings

EMAIL = {'email_enabled': True, 'smtp_host': 'smtp.example.org', 'smtp_port': 587,
         'smtp_security': 'starttls', 'smtp_username': 'hearth@example.org', 'smtp_password': 'app-password',
         'email_from': 'hearth@example.org', 'email_to': ['family@example.org']}


class Fakes:
    def __init__(self, fail=0):
        self.webhooks, self.emails, self.history = [], [], []
        self.fail = fail

    def webhook(self, url, payload):
        if self.fail:
            self.fail -= 1
            raise urllib.error.HTTPError(url, 503, 'unavailable', {}, None)
        self.webhooks.append((url, payload))

    def email(self, settings, message):
        self.emails.append(message)

    def observer(self, **fields):
        self.history.append(fields)


class NotifierTests(unittest.TestCase):
    def make(self, fakes, **settings):
        self.now = 0
        value = notification_settings(dict({'webhook_url': 'https://hooks.example.org/hearth/token-123'}, **settings))
        return Notifier(lambda: value, observer=fakes.observer, clock=lambda: self.now,
                        webhook=fakes.webhook, email=fakes.email,
                        wall_clock=lambda: datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc))

    def drain(self, notifier):
        while not notifier._queue.empty():
            notifier.deliver(notifier._queue.get_nowait())

    def test_alarm_goes_to_webhook_and_email_in_romanian(self):
        fakes = Fakes()
        notifier = self.make(fakes, **EMAIL)
        self.assertTrue(notifier.notify('emergency_help', 'The camera recognised the emergency hand signal. Check on the resident immediately.',
                                        data={'source': 'gesture'}))
        self.drain(notifier)
        url, payload = fakes.webhooks[0]
        self.assertEqual(url, 'https://hooks.example.org/hearth/token-123')
        self.assertEqual((payload['event'], payload['importance'], payload['alarm']), ('emergency_help', 'high', True))
        self.assertEqual(payload['data'], {'source': 'gesture'})
        self.assertEqual(payload['time'], '2026-12-11T12:00:00+00:00')
        self.assertIn('ajutor', payload['title'].lower())
        message = fakes.emails[0]
        self.assertTrue(message['Subject'].startswith('[ALARMĂ]'))
        self.assertEqual((message['Importance'], message['X-Priority']), ('High', '1'))
        self.assertEqual(message['To'], 'family@example.org')
        self.assertNotIn('app-password', message.as_string())
        self.assertEqual([h['value'] for h in fakes.history], ['sent', 'sent'])
        self.assertNotIn('token', json.dumps(fakes.history))

    def test_low_importance_filtering_and_rate_limit(self):
        fakes = Fakes()
        notifier = self.make(fakes, webhook_low=True, **EMAIL)  # e-mail keeps its default: alarms only
        values = {'temperature': 17.0, 'low': 20.0}
        self.assertTrue(notifier.notify('heating_on', 'Someone is home and it is cold ({temperature:.1f} °C, below {low:g} °C); heating requested.',
                                        values=values))
        self.assertFalse(notifier.notify('heating_on', 'again', values=values))  # within a minute
        self.assertTrue(notifier.notify('heating_off', 'Temperature reached {temperature:.1f} °C; heating stopped.',
                                        values={'temperature': 20.6}))
        self.now = 61
        self.assertTrue(notifier.notify('heating_on', 'again', values=values))
        self.drain(notifier)
        self.assertEqual([p['event'] for _, p in fakes.webhooks], ['heating_on', 'heating_off', 'heating_on'])
        self.assertEqual(fakes.webhooks[0][1]['importance'], 'low')
        self.assertIn('17.0 °C', fakes.webhooks[0][1]['message'])
        self.assertEqual(fakes.emails, [])
        fakes = Fakes()
        notifier = self.make(fakes, webhook_low=False)
        notifier.notify('lights_off', 'Lights switched off by hand gesture.')
        self.drain(notifier)
        self.assertEqual(fakes.webhooks, [])

    def test_alarm_retries_and_failures_are_recorded_without_secrets(self):
        fakes = Fakes(fail=1)
        notifier = self.make(fakes)
        with patch.object(notifications, 'HIGH_RETRIES', (0, 0)):
            notifier.notify('gas_alert', 'Consecutive raw ADC samples exceeded the configured experimental threshold.')
            self.drain(notifier)
        self.assertEqual(len(fakes.webhooks), 1)
        fakes = Fakes(fail=5)
        notifier = self.make(fakes)
        with patch.object(notifications, 'HIGH_RETRIES', (0, 0)), self.assertLogs(level='WARNING'):
            notifier.notify('gas_alert', 'x')
            self.drain(notifier)
        status = notifier.snapshot()['channels']['webhook']
        self.assertEqual((status['status'], status['detail']), ('failed', 'HTTP 503'))
        self.assertEqual(fakes.history[-1]['value'], 'failed')

    def test_queue_is_bounded(self):
        fakes = Fakes()
        notifier = Notifier(lambda: notification_settings(), max_queue=1, webhook=fakes.webhook)
        self.assertTrue(notifier.notify('emergency_help', 'a'))
        with self.assertLogs(level='WARNING'):
            self.assertFalse(notifier.notify('emergency_help', 'b'))
        self.assertEqual(notifier.snapshot()['dropped'], 1)

    def test_worker_thread_delivers_and_stops(self):
        fakes = Fakes()
        notifier = self.make(fakes)
        notifier.start()
        notifier.test()
        for _ in range(100):
            if fakes.webhooks:
                break
            threading.Event().wait(.02)
        notifier.stop()
        notifier.join(2)
        self.assertFalse(notifier.is_alive())
        self.assertEqual(fakes.webhooks[0][1]['event'], 'test')


class SettingsTests(unittest.TestCase):
    def test_webhook_url_rules(self):
        for good in ('https://hooks.example.org/x?token=1', 'http://192.168.1.20:8123/api/webhook/a',
                     'http://localhost:8080/h', ''):
            notification_settings({'webhook_url': good})
        for bad in ('http://hooks.example.org/x', 'ftp://example.org', 'https://user:pass@example.org/x',
                    'https://example.org/a b', 'https://', 'https://example.org:99999/'):
            with self.assertRaises(ValueError, msg=bad):
                notification_settings({'webhook_url': bad})

    def test_email_rules(self):
        notification_settings(EMAIL)
        for bad in ({'email_to': []}, {'email_to': ['x@y.org\nBcc: z@q.org']}, {'email_from': 'nobody'},
                    {'smtp_security': 'none'}, {'smtp_port': 0}, {'smtp_host': 'bad host'},
                    {'email_to': [f'a{i}@example.org' for i in range(6)]}):
            with self.assertRaises(ValueError, msg=bad):
                notification_settings(dict(EMAIL, **bad))
        local = notification_settings(dict(EMAIL, smtp_host='127.0.0.1', smtp_security='none', smtp_username=''))
        self.assertEqual(local['smtp_security'], 'none')

    def test_form_keeps_secrets_unless_cleared_and_public_view_hides_them(self):
        existing = notification_settings(dict(EMAIL, webhook_url='https://hooks.example.org/secret-token'))
        form = {'webhook_url': '', 'smtp_password': '', 'email_enabled': 'on', 'smtp_host': 'smtp.example.org',
                'smtp_port': '465', 'smtp_security': 'tls', 'email_from': 'hearth@example.org',
                'email_to': 'a@example.org, b@example.org', 'language': 'en'}
        kept = notification_settings(form, existing=existing, form=True)
        self.assertEqual(kept['webhook_url'], existing['webhook_url'])
        self.assertEqual(kept['smtp_password'], 'app-password')
        self.assertEqual(kept['email_to'], ['a@example.org', 'b@example.org'])
        self.assertFalse(kept['webhook_low'])
        cleared = notification_settings(dict(form, clear_webhook='on', clear_smtp_password='on'),
                                        existing=existing, form=True)
        self.assertEqual((cleared['webhook_url'], cleared['smtp_password']), ('', ''))
        view = public_settings(existing)
        self.assertNotIn('smtp_password', view)
        self.assertEqual(view['webhook_display'], 'https://hooks.example.org/…')
        self.assertNotIn('secret-token', json.dumps(view))


class WebhookTransportTests(unittest.TestCase):
    def test_posts_json_and_rejects_redirects(self):
        received = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers['Content-Length']))
                received.append((self.path, self.headers['Content-Type'], json.loads(body)))
                if self.path == '/redirect':
                    self.send_response(307)
                    self.send_header('Location', '/elsewhere')
                else:
                    self.send_response(204)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = HTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f'http://127.0.0.1:{server.server_port}'
        post_webhook(base + '/hook', {'event': 'test'}, timeout=2)
        self.assertEqual(received[0], ('/hook', 'application/json', {'event': 'test'}))
        with self.assertRaises(urllib.error.HTTPError):
            post_webhook(base + '/redirect', {'event': 'test'}, timeout=2)
        self.assertEqual(len(received), 2)


if __name__ == '__main__':
    unittest.main()
