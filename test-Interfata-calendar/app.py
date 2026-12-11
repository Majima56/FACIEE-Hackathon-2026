"""HTTP application. Creating it never opens hardware or starts workers.

Access model (user-directed, 2026-12-10): before the first-run setup record
exists, everything is open (bootstrap). After setup, every route requires an
operator session — a PIN login from anywhere (laptop/remote) or an RFID card
login from loopback only (the Pi touchscreen). Dillo without working cookies
falls back to a native HTTP Basic challenge with the same name+PIN.
"""

import os

from flask import Flask, Response, jsonify, redirect, render_template, request

from core.state import CARD_FINGERPRINT_TTL, StateStore
from Interfata.auth import (COOKIE_NAME, REALM, SESSION_TTL, FailureLimiter,
                            SessionStore, card_fingerprint_valid,
                            credentials_valid, is_loopback)
from Interfata.presentation import dashboard_view
from Interfata.setup import SetupStore, ValidationError, validate
from Interfata.thermostat import ThermostatSettings


HISTORY_PAGE = 50
HISTORY_KINDS = ("link", "boot", "dht", "gas", "pir", "relay", "rfid", "vision")


def create_app(state=None, setup_store=None, limiter=None, sessions=None, history=None):
    app = Flask(__name__)
    store = state if state is not None else StateStore()
    app.extensions["state_store"] = store
    app.extensions["history"] = history
    # SetupStore construction touches no disk; I/O happens on requests only.
    app.extensions["setup_store"] = setup_store if setup_store is not None else SetupStore()
    app.extensions["auth_limiter"] = limiter if limiter is not None else FailureLimiter()
    app.extensions["sessions"] = sessions if sessions is not None else SessionStore()
    app.extensions["thermostat_settings"] = ThermostatSettings(
        os.path.join(app.instance_path, "thermostat-settings.json"))

    def wants_basic():
        view = request.args.get("view")
        return view == "basic" or (view != "modern" and
                                   "dillo" in request.user_agent.string.lower())

    def operator_record():
        setup_store = app.extensions["setup_store"]
        if not setup_store.exists():
            return None
        return setup_store.load()

    def install_card_key(record):
        if record and record.get("pepper"):
            try:
                store.set_card_key(bytes.fromhex(record["pepper"]))
            except ValueError:
                pass

    def unauthorized():
        if wants_basic():
            # Native Basic challenge: the fallback for Dillo when cookies are off.
            response = Response(
                "<!doctype html><title>Hearth</title>"
                "<p>Operator authentication required.</p>", 401)
            response.headers["WWW-Authenticate"] = f'Basic realm="{REALM}", charset="UTF-8"'
            return response
        if request.path == "/api/state":
            return jsonify({"error": "authentication required"}), 401
        if request.method == "GET":
            return redirect("/login")
        return Response(
            "<!doctype html><title>Hearth</title>"
            "<p>Operator authentication required.</p>", 401)

    def too_many():
        response = Response(
            "<!doctype html><title>Hearth</title>"
            "<p>Too many failed attempts. Try again later.</p>", 429)
        response.headers["Retry-After"] = str(app.extensions["auth_limiter"].retry_after())
        return response

    @app.before_request
    def require_operator():
        record = operator_record()
        if record is None:
            return None  # bootstrap: setup and dashboard stay open pre-setup
        if request.path in ("/login", "/login/card", "/logout", "/setup"):
            return None  # auth endpoints enforce themselves (scope, card freshness)
        install_card_key(record)
        limiter = app.extensions["auth_limiter"]
        if limiter.blocked():
            return too_many()
        scope = app.extensions["sessions"].valid(request.cookies.get(COOKIE_NAME))
        if scope == "pin":
            return None
        if scope == "card" and is_loopback(request.remote_addr):
            return None  # card sessions never leave the device
        auth = request.authorization
        if auth is not None and auth.username is not None:
            if credentials_valid(record, auth.username, auth.password):
                limiter.record_success()
                return None
            limiter.record_failure()
        return unauthorized()

    @app.get("/")
    def index():
        basic = wants_basic()
        record = operator_record()
        return render_template("basic.html" if basic else "index.html",
                               dashboard=dashboard_view(store.snapshot()),
                               operator=record["name"] if record else None)

    @app.route("/setup", methods=["GET", "POST"])
    def setup():
        basic = wants_basic()
        template = "setup_basic.html" if basic else "setup.html"
        setup_store = app.extensions["setup_store"]
        if setup_store.exists():
            # First-run only: a reachable listener must not overwrite the account.
            # Delete the record file locally to re-run setup.
            if request.method == "POST":
                return render_template(template, already=True), 409
            return redirect("/")
        if request.method == "GET":
            return render_template(template, errors={}, values={}, card=False)

        values = {"name": request.form.get("name", ""),
                  "pin": request.form.get("pin", ""),
                  "confirm": request.form.get("confirm", "")}
        _, _, errors = validate(values["name"], values["pin"])
        if "pin" not in errors and values["pin"] != values["confirm"]:
            errors["confirm"] = "The PINs do not match."
        card_fp = None
        wants_card = request.form.get("register_card") == "1"
        if wants_card:
            card_fp = store.last_card_fingerprint(max_age=CARD_FINGERPRINT_TTL)
            if card_fp is None:
                errors["card"] = "No card scanned in the last seconds — tap it on the reader and retry."
        if errors:
            return render_template(template, errors=errors, values=values,
                                   card=wants_card), 400
        try:
            setup_store.save(values["name"], values["pin"], card_fingerprint=card_fp)
        except ValidationError as exc:
            return render_template(template, errors=dict(exc.errors), values=values,
                                   card=wants_card), 400
        install_card_key(setup_store.load())
        return redirect("/login" if not wants_basic() else "/?view=basic")

    @app.get("/login")
    def login_form():
        record = operator_record()
        if record is None:
            return redirect("/setup")
        if app.extensions["sessions"].valid(request.cookies.get(COOKIE_NAME)):
            return redirect("/")
        install_card_key(record)
        return render_template("login.html", error=None,
                               card_registered=bool(record.get("card_hmac")),
                               local=is_loopback(request.remote_addr))

    @app.post("/login")
    def login_pin():
        record = operator_record()
        if record is None:
            return redirect("/setup")
        limiter = app.extensions["auth_limiter"]
        if limiter.blocked():
            return too_many()
        name = request.form.get("name", "")
        pin = request.form.get("pin", "")
        if credentials_valid(record, name, pin):
            limiter.record_success()
            token = app.extensions["sessions"].create("pin")
            response = redirect("/")
            response.set_cookie(COOKIE_NAME, token, max_age=SESSION_TTL,
                                httponly=True, samesite="Lax", path="/",
                                secure=request.is_secure)
            return response
        limiter.record_failure()
        return render_template("login.html", error="Wrong name or PIN.",
                               card_registered=bool(record.get("card_hmac")),
                               local=is_loopback(request.remote_addr)), 401

    @app.post("/login/card")
    def login_card():
        record = operator_record()
        if record is None:
            return redirect("/setup")
        # The card is a physical, local credential: only the Pi itself may use it.
        if not is_loopback(request.remote_addr):
            return Response(
                "<!doctype html><title>Hearth</title>"
                "<p>Card login is only available on the device.</p>", 403)
        limiter = app.extensions["auth_limiter"]
        if limiter.blocked():
            return too_many()
        install_card_key(record)
        fingerprint = store.last_card_fingerprint(max_age=CARD_FINGERPRINT_TTL)
        if card_fingerprint_valid(record, fingerprint):
            limiter.record_success()
            token = app.extensions["sessions"].create("card")
            response = redirect("/")
            response.set_cookie(COOKIE_NAME, token, max_age=SESSION_TTL,
                                httponly=True, samesite="Lax", path="/",
                                secure=request.is_secure)
            return response
        limiter.record_failure()
        return render_template("login.html",
                               error="Card not recognized, or not tapped recently. Tap it and press the button again.",
                               card_registered=bool(record.get("card_hmac")),
                               local=True), 401

    @app.post("/logout")
    def logout():
        app.extensions["sessions"].revoke(request.cookies.get(COOKIE_NAME))
        response = redirect("/login")
        response.delete_cookie(COOKIE_NAME, path="/")
        return response

    @app.get("/history")
    def history_page():
        history_store = app.extensions["history"]
        selected_kind = request.args.get("kind", "")
        if selected_kind not in HISTORY_KINDS:
            selected_kind = ""
        try:
            before = int(request.args.get("before", ""))
        except ValueError:
            before = None
        events, older_than = [], None
        if history_store is not None:
            try:
                events = history_store.recent(HISTORY_PAGE + 1, kind=selected_kind or None,
                                              before=before)
            except ValueError:
                events = history_store.recent(HISTORY_PAGE, kind=selected_kind or None)
            if len(events) > HISTORY_PAGE:
                events = events[:HISTORY_PAGE]
                older_than = events[-1]["id"]
        for event in events:
            parts = [event.get("key"), event.get("value")]
            event["label"] = " \u00b7 ".join(p for p in parts if p) or "\u2014"
        return render_template("history.html", events=events, kinds=HISTORY_KINDS,
                               selected_kind=selected_kind, older_than=older_than,
                               disabled=history_store is None)

    @app.get("/api/history")
    def api_history():
        history_store = app.extensions["history"]
        if history_store is None:
            return jsonify({"error": "event history is disabled"}), 404
        try:
            limit = int(request.args.get("limit", 100))
            before = request.args.get("before", type=int)
            events = history_store.recent(limit, kind=request.args.get("kind") or None,
                                          before=before)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify(events=events)

    @app.route("/api/thermostat", methods=["GET", "POST"])
    def api_thermostat():
        settings = app.extensions["thermostat_settings"]
        if request.method == "GET":
            return jsonify(settings=settings.load(), mode="simulated", controls_heater=False)
        if not request.is_json:
            return jsonify(error="Send settings as JSON"), 415
        try:
            saved = settings.save(request.get_json(silent=False))
        except (ValueError, TypeError) as exc:
            return jsonify(error=str(exc)), 400
        return jsonify(settings=saved, mode="simulated", controls_heater=False)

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

