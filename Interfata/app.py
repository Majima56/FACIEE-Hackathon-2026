"""Read-only HTTP application. Creating it never opens hardware or starts workers."""

from flask import Flask, jsonify, redirect, render_template, request

from core.state import StateStore
from Interfata.presentation import dashboard_view
from Interfata.setup import SetupStore, ValidationError, validate


def create_app(state=None, setup_store=None):
    app = Flask(__name__)
    store = state if state is not None else StateStore()
    app.extensions["state_store"] = store
    # SetupStore construction touches no disk; I/O happens on requests only.
    app.extensions["setup_store"] = setup_store if setup_store is not None else SetupStore()

    def wants_basic():
        view = request.args.get("view")
        return view == "basic" or (view != "modern" and
                                   "dillo" in request.user_agent.string.lower())

    @app.get("/")
    def index():
        basic = wants_basic()
        return render_template("basic.html" if basic else "index.html",
                               dashboard=dashboard_view(store.snapshot()))

    @app.route("/setup", methods=["GET", "POST"])
    def setup():
        basic = wants_basic()
        template = "setup_basic.html" if basic else "setup.html"
        store_setup = app.extensions["setup_store"]
        if store_setup.exists():
            # Setup is first-run only; a reachable listener must not be able to
            # overwrite the operator account. Delete the record file locally to re-run.
            if request.method == "POST":
                return render_template(template, already=True), 409
            return redirect("/")
        if request.method == "GET":
            return render_template(template, errors={}, values={})

        values = {"name": request.form.get("name", ""),
                  "pin": request.form.get("pin", ""),
                  "confirm": request.form.get("confirm", "")}
        _, _, errors = validate(values["name"], values["pin"])
        if "pin" not in errors and values["pin"] != values["confirm"]:
            errors["confirm"] = "The PINs do not match."
        if errors:
            return render_template(template, errors=errors, values=values), 400
        try:
            store_setup.save(values["name"], values["pin"])
        except ValidationError as exc:
            return render_template(template, errors=dict(exc.errors),
                                   values=values), 400
        return redirect("/")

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
