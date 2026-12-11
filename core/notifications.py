"""Outbound caretaker notifications: JSON webhook and e-mail (SMTP).

Settings are validated here and stored by Management in its private SQLite
database (0600). Delivery runs on one background thread with a bounded queue,
so acquisition, policies and HTTP requests never wait for the network.

Importance is ``high`` (alarm: emergency signal, intrusion, gas, possible fall)
or ``low`` (comfort automations: thermostat, lights). Each channel can opt out
of low-importance messages. Payloads contain the event kind, a short message
and a few bounded values; never credentials, card identifiers or camera frames.
Delivery is best effort: a failure is recorded and shown, and high-importance
messages are retried twice. Nothing here is a certified alarm-receiving service.
"""
from collections import deque
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
import ipaddress
import json
import logging
import queue
import re
import smtplib
import socket
import ssl
from threading import Event, Lock, Thread
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from Interfata.localization import translate_to

IMPORTANCE = ('high', 'low')
EVENT_IMPORTANCE = {
    'emergency_help': 'high', 'intrusion_alert': 'high', 'gas_alert': 'high', 'possible_fall': 'high',
    # Sent with the same reach as the alarm so every contact learns it was handled.
    'emergency_acknowledged': 'high',
    # Caretaker alerts (policies/care.py): experimental indications, each asks for a check in person.
    'unconscious': 'high', 'seizure': 'high', 'stroke_signs': 'high', 'catatonia': 'high',
    'bathroom_overstay': 'high', 'late_wake': 'high', 'agitation': 'high',
    'heating_on': 'low', 'heating_off': 'low', 'cooling_on': 'low', 'cooling_off': 'low',
    'lights_on': 'low', 'lights_off': 'low',
}
EVENT_TITLES = {
    'emergency_help': 'Emergency: the resident is asking for help',
    'emergency_acknowledged': 'Emergency alert acknowledged',
    'intrusion_alert': 'Security alarm: motion while the alarm was armed',
    'gas_alert': 'Gas alert (experimental sensor)',
    'possible_fall': 'Possible fall detected (experimental)',
    'unconscious': 'Possible loss of consciousness (experimental)',
    'seizure': 'Possible seizure (experimental)',
    'stroke_signs': 'Possible stroke signs, FAST (experimental)',
    'catatonia': 'Person motionless while upright for a long time',
    'bathroom_overstay': 'Long stay in the bathroom',
    'late_wake': 'Resident has not got up at the usual time',
    'agitation': 'Restlessness during sleeping hours',
    'heating_on': 'Thermostat: heating on', 'heating_off': 'Thermostat: heating off',
    'cooling_on': 'Thermostat: ventilation / open window', 'cooling_off': 'Thermostat: ventilation off',
    'lights_on': 'Lights on', 'lights_off': 'Lights off',
    'test': 'Test notification',
}
NOTIFICATION_DEFAULTS = {
    'language': 'ro', 'webhook_url': '', 'webhook_low': True,
    'email_enabled': False, 'smtp_host': '', 'smtp_port': 587, 'smtp_security': 'starttls',
    'smtp_username': '', 'smtp_password': '', 'email_from': '', 'email_to': [], 'email_low': False,
}
DATA_LABELS = {'source': 'Source:', 'temperature': 'Temperature (°C):', 'low': 'Heating threshold (°C):',
               'high': 'Ventilation threshold (°C):', 'occupancy': 'Presence:', 'minutes': 'Minutes:'}
ALARM_KINDS = ('emergency_help', 'intrusion_alert', 'gas_alert', 'possible_fall', 'unconscious', 'seizure', 'stroke_signs')
SMTP_SECURITY = ('starttls', 'tls', 'none')
LOW_INTERVAL = 60          # seconds between low-importance messages of one kind
HIGH_RETRIES = (5, 20)     # waits before the 2nd and 3rd attempt
TIMEOUT = 10
MAX_RECIPIENTS = 5
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?")
HOSTNAME = re.compile(r'(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?)*')


def _local_or_private(host):
    if host == 'localhost':
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private


def _validate_webhook(url):
    url = (url or '').strip()
    if not url:
        return ''
    if len(url) > 512 or not url.isprintable() or any(c.isspace() for c in url):
        raise ValueError('The webhook URL must be a single line of at most 512 characters')
    parts = urlsplit(url)
    try:
        parts.port
    except ValueError:
        raise ValueError('The webhook URL has an invalid port') from None
    if parts.scheme not in ('https', 'http') or not parts.hostname:
        raise ValueError('The webhook URL must start with https://')
    if parts.username or parts.password:
        raise ValueError('Put webhook tokens in the path or query, not in user:password@')
    if parts.scheme == 'http' and not _local_or_private(parts.hostname):
        raise ValueError('Plain http:// is accepted only for localhost or a private IP address; use https://')
    return url


def _addresses(raw):
    if isinstance(raw, str):
        raw = [part for part in re.split(r'[\s,;]+', raw) if part]
    if not isinstance(raw, list) or len(raw) > MAX_RECIPIENTS:
        raise ValueError(f'Enter at most {MAX_RECIPIENTS} e-mail recipients')
    for address in raw:
        if not isinstance(address, str) or not EMAIL.fullmatch(address):
            raise ValueError('Enter valid e-mail addresses (name@example.org)')
    return list(dict.fromkeys(raw))


def notification_settings(values=None, *, existing=None, form=False):
    """Validate stored JSON or an HTML form.

    In a form, a blank password or webhook URL keeps ``existing`` unless the
    matching clear_* box is checked, so neither secret is echoed to the browser.
    """
    values = values or {}
    base = dict(NOTIFICATION_DEFAULTS, **(existing or {}))

    def flag(key):
        if form:
            return values.get(key) in ('1', 'on', 'yes')
        raw = values.get(key, base[key])
        if type(raw) is not bool:
            raise ValueError(f'{key} must be true or false')
        return raw

    def text(key, limit):
        raw = values.get(key, '' if form else base[key])
        if not isinstance(raw, str) or len(raw) > limit or (raw and not raw.isprintable()):
            raise ValueError(f'{key} must be printable text of at most {limit} characters')
        return raw.strip()

    language = values.get('language', base['language'])
    if language not in ('ro', 'en'):
        raise ValueError('Notification language must be ro or en')
    port = values.get('smtp_port', base['smtp_port'])
    if isinstance(port, str) and port.strip().isdigit() and len(port.strip()) <= 5:
        port = int(port.strip())
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError('SMTP port must be between 1 and 65535')
    security = values.get('smtp_security', base['smtp_security'])
    if security not in SMTP_SECURITY:
        raise ValueError('Choose STARTTLS, TLS or (local relay only) no encryption')
    result = {
        'language': language,
        'webhook_url': _validate_webhook(values.get('webhook_url', '' if form else base['webhook_url'])),
        'webhook_low': flag('webhook_low'),
        'email_enabled': flag('email_enabled'),
        'smtp_host': text('smtp_host', 253), 'smtp_port': port, 'smtp_security': security,
        'smtp_username': text('smtp_username', 254),
        'email_from': text('email_from', 254),
        'email_to': _addresses(values.get('email_to', '' if form else base['email_to'])),
        'email_low': flag('email_low'),
    }
    if form and not result['webhook_url'] and values.get('clear_webhook') not in ('1', 'on', 'yes'):
        result['webhook_url'] = base['webhook_url']
    password = values.get('smtp_password', '' if form else base['smtp_password'])
    if not isinstance(password, str) or len(password) > 256 or '\n' in password or '\r' in password:
        raise ValueError('SMTP password must be a single line of at most 256 characters')
    if form and not password and values.get('clear_smtp_password') not in ('1', 'on', 'yes'):
        password = base['smtp_password']
    result['smtp_password'] = password
    if result['smtp_host'] and not HOSTNAME.fullmatch(result['smtp_host']):
        raise ValueError('Enter a valid SMTP server host name')
    if result['email_from'] and not EMAIL.fullmatch(result['email_from']):
        raise ValueError('Enter a valid sender e-mail address')
    if result['email_enabled']:
        if not result['smtp_host'] or not result['email_from'] or not result['email_to']:
            raise ValueError('E-mail needs an SMTP server, a sender and at least one recipient')
        if security == 'none' and not _local_or_private(result['smtp_host']):
            raise ValueError('Unencrypted SMTP is accepted only for a localhost or private-network relay')
        if security == 'none' and result['smtp_username']:
            raise ValueError('Do not send an SMTP password without encryption')
    return result


def public_settings(settings):
    """Safe for templates: no password and only the webhook's scheme and host."""
    url = settings['webhook_url']
    parts = urlsplit(url) if url else None
    return dict({k: v for k, v in settings.items() if k not in ('smtp_password', 'webhook_url')},
                webhook_configured=bool(url),
                webhook_display=f'{parts.scheme}://{parts.hostname}/…' if parts else '',
                smtp_password_configured=bool(settings['smtp_password']))


def post_webhook(url, payload, *, timeout=TIMEOUT):
    request = urllib.request.Request(url, data=json.dumps(payload).encode(), method='POST',
                                     headers={'Content-Type': 'application/json',
                                              'User-Agent': 'Hearth-Berry-notifier/1'})
    # Do not follow redirects: a redirect could silently drop the POST body.
    opener = urllib.request.build_opener(_NoRedirect)
    with opener.open(request, timeout=timeout) as response:
        if not 200 <= response.status < 300:
            raise urllib.error.HTTPError(url, response.status, 'unexpected status', response.headers, None)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def send_email(settings, message, *, timeout=TIMEOUT):
    context = ssl.create_default_context()
    host, port = settings['smtp_host'], settings['smtp_port']
    if settings['smtp_security'] == 'tls':
        client = smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
    else:
        client = smtplib.SMTP(host, port, timeout=timeout)
    with client:
        if settings['smtp_security'] == 'starttls':
            client.starttls(context=context)
        if settings['smtp_username']:
            client.login(settings['smtp_username'], settings['smtp_password'])
        client.send_message(message)


def _failure(exc):
    """Short reason without URLs, addresses or server responses."""
    if isinstance(exc, urllib.error.HTTPError):
        return f'HTTP {exc.code}'
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return 'SMTP authentication failed'
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return 'Recipients refused'
    if isinstance(exc, (ssl.SSLError, ssl.CertificateError)):
        return 'TLS error'
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return 'Timed out'
    if isinstance(exc, (urllib.error.URLError, ConnectionError, socket.gaierror, OSError)):
        return 'Connection failed'
    return type(exc).__name__


class Notifier(Thread):
    """Bounded background delivery. ``settings`` is a zero-argument callable."""

    def __init__(self, settings, *, observer=None, clock=time.monotonic, webhook=post_webhook,
                 email=send_email, wall_clock=None, max_queue=32):
        super().__init__(name='notifier', daemon=True)
        self._settings, self._observer, self._clock = settings, observer, clock
        self._webhook, self._email = webhook, email
        self._wall = wall_clock or (lambda: datetime.now(timezone.utc))
        self._queue = queue.Queue(maxsize=max_queue)
        self._stopping = Event()
        self._lock = Lock()
        self._last_low = {}
        self._dropped = 0
        self._channels = {'webhook': None, 'email': None}
        self._recent = deque(maxlen=10)

    def notify(self, kind, message, *, importance=None, values=None, data=None):
        """Queue one notification without blocking. Returns False if not queued."""
        importance = importance or EVENT_IMPORTANCE.get(kind)
        if importance not in IMPORTANCE:
            raise ValueError('Unknown notification importance')
        now = self._clock()
        with self._lock:
            if importance == 'low' and kind != 'test':
                previous = self._last_low.get(kind)
                if previous is not None and now - previous < LOW_INTERVAL:
                    return False
                self._last_low[kind] = now
        item = {'kind': kind, 'importance': importance, 'message': message,
                'values': dict(values or {}), 'data': dict(data or {}),
                'time': self._wall().isoformat(timespec='seconds')}
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            with self._lock:
                self._dropped += 1
            logging.warning('Notification queue full; %s notification dropped', kind)
            return False
        return True

    def test(self):
        return self.notify('test', 'This is a test notification from Hearth-Berry. No action is needed.',
                           importance='high')

    def stop(self):
        self._stopping.set()

    def run(self):
        while not self._stopping.is_set():
            try:
                item = self._queue.get(timeout=.5)
            except queue.Empty:
                continue
            self.deliver(item)

    def _record(self, channel, item, status, detail=None):
        entry = {'channel': channel, 'kind': item['kind'], 'importance': item['importance'],
                 'status': status, 'detail': detail, 'time': self._wall().isoformat(timespec='seconds')}
        with self._lock:
            self._channels[channel] = entry
            self._recent.append(entry)
        if self._observer:
            try:
                self._observer(kind='notification', key=channel, value=status,
                               detail=f"{item['kind']} · {item['importance']}" + (f' · {detail}' if detail else ''))
            except Exception:
                logging.exception('Notification observer failed')

    def _attempts(self, item, send):
        waits = HIGH_RETRIES if item['importance'] == 'high' else ()
        for attempt in range(len(waits) + 1):
            try:
                send()
                return None
            except Exception as exc:
                reason = _failure(exc)
                if attempt == len(waits) or self._stopping.wait(waits[attempt]):
                    return reason

    def deliver(self, item):
        """Send one queued item on every applicable channel (worker thread)."""
        try:
            settings = self._settings()
        except Exception:
            logging.exception('Notification settings unavailable')
            return
        language = settings['language']
        title = translate_to(language, EVENT_TITLES.get(item['kind'], item['kind']))
        body = translate_to(language, item['message'], **item['values'])
        low = item['importance'] == 'low'
        if settings['webhook_url'] and not (low and not settings['webhook_low']):
            payload = {'source': 'hearth-berry', 'event': item['kind'], 'importance': item['importance'],
                       'alarm': item['kind'] in ALARM_KINDS,
                       'title': title, 'message': body, 'data': item['data'], 'time': item['time']}
            failure = self._attempts(item, lambda: self._webhook(settings['webhook_url'], payload))
            if failure:
                logging.warning('Webhook notification failed: %s', failure)
            self._record('webhook', item, 'failed' if failure else 'sent', failure)
        if settings['email_enabled'] and not (low and not settings['email_low']):
            message = self._message(settings, item, title, body)
            failure = self._attempts(item, lambda: self._email(settings, message))
            if failure:
                logging.warning('E-mail notification failed: %s', failure)
            self._record('email', item, 'failed' if failure else 'sent', failure)

    @staticmethod
    def _message(settings, item, title, body):
        language = settings['language']
        message = EmailMessage()
        label = translate_to(language, 'ALARM') if item['kind'] in ALARM_KINDS else 'Hearth-Berry'
        message['Subject'] = f'[{label}] {title}'
        message['From'] = settings['email_from']
        message['To'] = ', '.join(settings['email_to'])
        message['Date'] = formatdate(localtime=True)
        message['Message-ID'] = make_msgid(domain='hearth-berry.local')
        message['Auto-Submitted'] = 'auto-generated'
        if item['kind'] in ALARM_KINDS:
            message['Importance'] = 'High'
            message['X-Priority'] = '1'
        elif item['importance'] == 'low':
            message['Importance'] = 'Low'
            message['X-Priority'] = '5'
        lines = [title, '', body, '']
        for key, value in item['data'].items():
            label = translate_to(language, DATA_LABELS.get(key, key))
            shown = translate_to(language, value) if isinstance(value, str) else value
            lines.append(f'{label} {shown}' if label.endswith(':') else f'{label}: {shown}')
        lines += ['', translate_to(language, 'Time (UTC):') + ' ' + item['time'],
                  translate_to(language, 'Sent automatically by the Hearth-Berry smart-home prototype. '
                                         'Verify the situation in person; detections can be wrong.')]
        message.set_content('\n'.join(lines))
        return message

    def snapshot(self):
        with self._lock:
            return {'channels': {k: dict(v) if v else None for k, v in self._channels.items()},
                    'recent': [dict(entry) for entry in self._recent],
                    'queued': self._queue.qsize(), 'dropped': self._dropped}
