"""Cached dashboard and optional administration. Never starts hardware workers."""

import secrets
import hashlib
import hmac
import sqlite3
from Interfata.localization import browser_locale, translate
from Interfata.appearance import browser_theme
from flask import Flask, g, jsonify, redirect, render_template, request, Response, url_for
from Interfata.access import access_connection_allowed, local_connection, validate_form
from Interfata.auth import COOKIE_NAME, SessionStore, authenticate, client_key, resolve_identity

HISTORY_KINDS = ('dht', 'gas', 'pir', 'relay', 'rfid', 'boot', 'link', 'vision', 'policy', 'action', 'notification',
                 'security')
HISTORY_PAGE = 50
HISTORY_LABELS = {
    'dht': 'Temperature and humidity', 'gas': 'Gas', 'pir': 'Motion', 'relay': 'Relay',
    'rfid': 'RFID', 'boot': 'Startup', 'link': 'Connection', 'vision': 'AI observations',
    'policy': 'Policy', 'action': 'Action', 'notification': 'Notifications', 'security': 'Security',
}

from core.state import StateStore
from Interfata.presentation import dashboard_view
from core.firmware import TARGETS as FIRMWARE_TARGETS
from Interfata.management import FIRMWARE_ERRORS, OPERATION_LABELS, register_management
from Interfata.system import system_view
from Interfata.console import register_console


def create_app(state=None, *, management=None, history=None, protect=True, allow_lan_http=False, feed=None):
    app = Flask(__name__)
    browser_locale(app)
    browser_theme(app)
    app.config['MAX_CONTENT_LENGTH'] = 16 * 1024
    app.config['ALLOW_LAN_HTTP'] = allow_lan_http
    store = state if state is not None else StateStore()
    app.extensions["state_store"] = store
    app.extensions['history'] = history
    sessions = app.extensions['sessions'] = SessionStore()
    login_cookie = 'hearth_login_csrf'
    logout_key = secrets.token_bytes(32)

    def logout_csrf(token):
        return hmac.new(logout_key, token.encode(), hashlib.sha256).hexdigest()
    demo_open = store.demo and management is None

    def wants_basic():
        view = request.args.get('view')
        return view == 'basic' or (view != 'modern' and 'dillo' in request.user_agent.string.lower())

    def unauthorized(outcome='invalid'):
        if outcome == 'limited':
            return Response(translate('Too many failed sign-ins. Retry in one minute.'), 429, headers={'Retry-After': '60'})
        if request.path.startswith('/api/'):
            return jsonify(error='authentication required'), 401
        if wants_basic() or request.authorization:
            return Response(translate('Authentication required.'), 401, headers={'WWW-Authenticate': 'Basic realm="Hearth-Berry", charset="UTF-8"'})
        return redirect(url_for('login', view=request.args.get('view'), lang=request.args.get('lang')))

    @app.before_request
    def gate():
        endpoint = request.endpoint or ''
        if endpoint == 'static' or not endpoint:
            return None
        if not protect and not endpoint.startswith(('management.', 'console.')):
            return None
        if not access_connection_allowed():
            return Response(translate('Private application access requires HTTPS or localhost/SSH forwarding.'), 403)
        if endpoint.startswith(('management.', 'console.')):
            return None  # their stricter role checks share the identity/session service
        if endpoint in ('login', 'setup'):
            return None
        if demo_open and local_connection():
            return None
        if management is None:
            if request.path.startswith('/api/'):
                return jsonify(error='administrator setup required'), 503
            return redirect(url_for('setup', view=request.args.get('view'), lang=request.args.get('lang')))
        outcome, identity = resolve_identity(management, sessions)
        if identity is None:
            return unauthorized(outcome)

    @app.get('/setup')
    def setup():
        if management is not None:
            return redirect(url_for('login', view=request.args.get('view'), lang=request.args.get('lang')))
        return render_template('management_unconfigured.html'), 503

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        if management is None:
            return redirect(url_for('setup', view=request.args.get('view'), lang=request.args.get('lang')))
        if request.method == 'GET':
            csrf = secrets.token_urlsafe(32)
            response = app.make_response(render_template('login.html', csrf=csrf, error=None))
            response.set_cookie(login_cookie, csrf, max_age=600, httponly=True, samesite='Strict', secure=request.is_secure)
            return response
        login_csrf = request.cookies.get(login_cookie)
        if not login_csrf:
            return Response(translate('Reload the sign-in form or use native Basic authentication.'), 403)
        validate_form(login_csrf)
        outcome, identity = authenticate(management, request.form.get('name'), request.form.get('password'), fresh=True)
        if identity is None:
            response = app.make_response((render_template('login.html', csrf=login_csrf,
                error='Too many attempts. Retry in one minute.' if outcome == 'limited' else 'Invalid credentials or recent card scan required.'),
                429 if outcome == 'limited' else 401))
            if outcome == 'limited':
                response.headers['Retry-After'] = '60'
            return response
        sessions.revoke(request.cookies.get(COOKIE_NAME))
        token, ttl = sessions.create(identity, client_key())
        response = redirect(url_for('index', view=request.args.get('view'), lang=request.args.get('lang')), code=303)
        response.delete_cookie(login_cookie, secure=request.is_secure, samesite='Strict')
        response.set_cookie(COOKIE_NAME, token, max_age=ttl, httponly=True, samesite='Strict', secure=request.is_secure, path='/')
        return response

    @app.post('/logout')
    def logout():
        token = request.cookies.get(COOKIE_NAME)
        if not token:
            return Response(translate('No browser session to sign out.'), 400)
        validate_form(logout_csrf(token))
        identity = getattr(g, 'identity', None)
        if identity and identity.resident:
            management.residents.revoke(identity.resident.card_id)
            sessions.revoke_resident(identity.resident.card_id)
        sessions.revoke(token)
        response = redirect(url_for('login', view=request.args.get('view'), lang=request.args.get('lang')), code=303)
        response.delete_cookie(COOKIE_NAME, path='/', secure=request.is_secure, samesite='Strict')
        return response

    register_management(app, store, management, feed=feed)
    register_console(app, store, management)

    @app.context_processor
    def application_shell():
        view = request.args.get('view')
        basic = view == 'basic' or (view != 'modern' and 'dillo' in request.user_agent.string.lower())
        language_args = {'lang': 'en'} if g.language == 'en' else {}

        def nav_url(endpoint, **args):
            return url_for(endpoint, view='basic' if basic else 'modern', **language_args, **args)
        identity = getattr(g, 'identity', None)
        entries = [('index', 'Overview'), ('management.vision', 'Video and AI'), ('system', 'System'), ('history_page', 'History'),
                   ('management.index', 'Device'), ('management.sensors', 'Sensors'),
                   ('management.cards', 'RFID cards'), ('management.security', 'Household'),
                   ('management.automation', 'Automations'), ('management.care', 'Care alerts'),
                   ('management.outputs', 'Doors and lights'), ('management.notifications', 'Notifications'),
                   ('console.start', 'Resident console')]
        if protect and not (demo_open and local_connection()):
            if identity is None:
                entries = [('login', 'Sign in'), ('console.start', 'Resident sign-in')] if management else [('setup', 'Setup')]
            elif identity.scope == 'resident':
                entries = [entry for entry in entries if not entry[0].startswith('management.')]
        token = request.cookies.get(COOKIE_NAME)
        # A caretaker who opens the resident console leaves the caretaker view; a resident
        # sign-in in this browser then replaces the caretaker session. Say so before the click.
        caretaker = identity is not None and identity.scope != 'resident'
        navigation = [dict(label=label, url=nav_url(endpoint), active=request.endpoint == endpoint or
                           (endpoint == 'console.start' and request.endpoint == 'console.account'),
                           note='Separate resident account: a card and PIN sign-in here signs you out as caretaker.'
                           if caretaker and endpoint == 'console.start' else None)
                      for endpoint, label in entries]
        return dict(basic=basic, nav_url=nav_url, navigation=navigation,
                    logout_token=logout_csrf(token) if token and identity else None,
                    view_switch_url=url_for(request.endpoint or 'index',
                                            **(request.view_args or {}), view='modern' if basic else 'basic', **language_args))

    def snapshot_with_system():
        snapshot = store.snapshot()
        control = management.system_snapshot(snapshot) if management else None
        return snapshot, system_view(snapshot, control), control

    @app.get("/")
    def index():
        view = request.args.get("view")
        basic = view == "basic" or (view != "modern" and
                                    "dillo" in request.user_agent.string.lower())
        snapshot, readiness, _ = snapshot_with_system()
        return render_template("basic.html" if basic else "index.html",
                               dashboard=dashboard_view(snapshot), system=readiness)

    @app.get('/system')
    def system():
        snapshot, readiness, _ = snapshot_with_system()
        identity = getattr(g, 'identity', None)
        firmware = {'caretaker': management is not None and identity is not None and identity.scope != 'resident',
                    'targets': FIRMWARE_TARGETS, 'error': FIRMWARE_ERRORS.get(request.args.get('firmware_error'))}
        if firmware['caretaker']:
            firmware.update(credentials=management.firmware_credentials_status(), csrf=management.config.csrf,
                            config_path=str(management.config.path))
        return render_template('system.html', system=readiness, dashboard=dashboard_view(snapshot), firmware=firmware)

    @app.get("/history")
    def history_page():
        history_store = app.extensions["history"]
        selected_kind = request.args.get("kind", "")
        if selected_kind not in HISTORY_KINDS:
            selected_kind = ""
        try:
            before = int(request.args.get("before", ""))
        except ValueError:
            if 'before' in request.args:
                return Response(translate('Invalid history cursor'), 400)
            before = None
        events, older_than = [], None
        if history_store is not None:
            try:
                events = history_store.recent(HISTORY_PAGE + 1, kind=selected_kind or None,
                                              before=before)
            except ValueError:
                return Response(translate('Invalid history cursor'), 400)
            except sqlite3.Error:
                return Response(translate('Event history unavailable'), 503)
            if len(events) > HISTORY_PAGE:
                events = events[:HISTORY_PAGE]
                older_than = events[-1]["id"]
        for event in events:
            key, value = event.get('key'), event.get('value')
            if event['kind'] == 'link' and key == 'arduino_telemetry':
                key = translate('Arduino measurement packets')
                labels = {'receiving': 'Receiving live packets', 'stale': 'No recent packets'}
                value = translate(labels.get(value, value))
            elif event['kind'] == 'security' and key == 'firmware_credentials':
                key, value = translate('Firmware bundle with credentials'), translate('Downloaded')
            parts = [key, value]
            event["label"] = " \u00b7 ".join(p for p in parts if p) or "\u2014"
        return render_template("history.html", events=events, kinds=HISTORY_KINDS,
                               selected_kind=selected_kind, older_than=older_than,
                               disabled=history_store is None,
                               event_kind=lambda kind: translate(HISTORY_LABELS.get(kind, kind)))

    @app.get("/api/history")
    def api_history():
        history_store = app.extensions["history"]
        if history_store is None:
            return jsonify({"error": "event history is disabled"}), 404
        try:
            limit = int(request.args.get("limit", 100))
            before = int(request.args["before"]) if "before" in request.args else None
            events = history_store.recent(limit, kind=request.args.get("kind") or None,
                                          before=before)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except sqlite3.Error:
            return jsonify(error="event history unavailable"), 503
        return jsonify(events=events)

    @app.get("/api/state")
    def api_state():
        snapshot, readiness, control = snapshot_with_system()
        result = dict(snapshot, presentation=dashboard_view(snapshot), system=readiness)
        identity = getattr(g, 'identity', None)
        if control and identity and identity.scope == 'admin':
            result['device_check'] = {
                'firmware': translate(control['firmware'] or 'Not confirmed'),
                'operation': translate(OPERATION_LABELS[control['operation_status']]),
                'outcome': translate(control['outcome']),
                'pending': control['pending'], 'can_check': control['can_check'],
                'enrollment': {
                    'phase': control['enrollment_phase'], 'active': control['enrollment_active'],
                    'can_start': control['can_enroll'], 'message': translate(control['enrollment_message']),
                    'card_id': control['enrolled_card_id'],
                },
            }
        return jsonify(result)

    @app.after_request
    def response_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.vary.add("User-Agent")
        response.headers["X-Content-Type-Options"] = "nosniff"
        # Keep the browser's Origin on same-origin form submissions for CSRF checks.
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; img-src 'self'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        return response

    return app
