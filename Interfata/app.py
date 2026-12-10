"""Cached dashboard and optional administration. Never starts hardware workers."""

from flask import Flask, jsonify, render_template, request, url_for

from core.state import StateStore
from Interfata.presentation import dashboard_view
from Interfata.management import register_management
from Interfata.system import system_view
from Interfata.console import register_console


def create_app(state=None, *, management=None):
    app = Flask(__name__)
    app.config['MAX_CONTENT_LENGTH'] = 16 * 1024
    store = state if state is not None else StateStore()
    app.extensions["state_store"] = store
    register_management(app, store, management)
    register_console(app, store, management)

    @app.context_processor
    def application_shell():
        view = request.args.get('view')
        basic = view == 'basic' or (view != 'modern' and 'dillo' in request.user_agent.string.lower())
        def nav_url(endpoint):
            return url_for(endpoint, view='basic' if basic else 'modern')
        entries = [('index', 'Overview'), ('system', 'System'),
                   ('management.index', 'Device'), ('management.sensors', 'Sensors'),
                   ('management.cards', 'RFID cards'), ('management.security', 'Household'),
                   ('console.start', 'Resident console')]
        navigation = [dict(label=label, url=nav_url(endpoint), active=request.endpoint == endpoint or
                           (endpoint == 'console.start' and request.endpoint == 'console.account'))
                      for endpoint, label in entries]
        return dict(basic=basic, nav_url=nav_url, navigation=navigation,
                    view_switch_url=url_for(request.endpoint or 'index',
                                            **(request.view_args or {}), view='modern' if basic else 'basic'))

    def snapshot_with_system():
        snapshot = store.snapshot()
        control = management.system_snapshot() if management else None
        return snapshot, system_view(snapshot, control)

    @app.get("/")
    def index():
        view = request.args.get("view")
        basic = view == "basic" or (view != "modern" and
                                    "dillo" in request.user_agent.string.lower())
        snapshot, readiness = snapshot_with_system()
        return render_template("basic.html" if basic else "index.html",
                               dashboard=dashboard_view(snapshot), system=readiness)

    @app.get('/system')
    def system():
        snapshot, readiness = snapshot_with_system()
        return render_template('system.html', system=readiness, dashboard=dashboard_view(snapshot))

    @app.get("/api/state")
    def api_state():
        snapshot, readiness = snapshot_with_system()
        return jsonify(**snapshot, presentation=dashboard_view(snapshot), system=readiness)

    @app.after_request
    def response_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.vary.add("User-Agent")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; img-src 'self'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        return response

    return app
