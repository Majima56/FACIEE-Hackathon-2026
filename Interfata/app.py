"""Read-only HTTP application. Creating it never opens hardware or starts workers."""

from flask import Flask, jsonify, render_template, request

from core.state import StateStore
from Interfata.presentation import dashboard_view


def create_app(state=None):
    app = Flask(__name__)
    store = state if state is not None else StateStore()
    app.extensions["state_store"] = store

    @app.get("/")
    def index():
        view = request.args.get("view")
        basic = view == "basic" or (view != "modern" and
                                    "dillo" in request.user_agent.string.lower())
        return render_template("basic.html" if basic else "index.html",
                               dashboard=dashboard_view(store.snapshot()))

    @app.get("/api/state")
    def api_state():
        snapshot = store.snapshot()
        return jsonify(**snapshot, presentation=dashboard_view(snapshot))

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
