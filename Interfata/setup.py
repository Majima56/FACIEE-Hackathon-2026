"""Explicit, token-protected localhost bootstrap of the canonical admin config."""
import secrets
from pathlib import Path
from Interfata.localization import browser_locale, translate
from flask import Flask, render_template, request, Response
from core.management import ManagementConfig
from Interfata.access import local_connection


def create_setup_app(path, token):
    path = Path(path).expanduser().absolute()
    app = Flask(__name__)
    browser_locale(app)
    app.config['MAX_CONTENT_LENGTH'] = 4096

    @app.before_request
    def require_local():
        if not local_connection():
            return Response(translate('Local setup only.'), status=403)

    @app.route('/', methods=['GET', 'POST'])
    @app.route('/setup', methods=['GET', 'POST'])
    def setup():
        if path.exists():
            return render_template('setup.html', already=True), 409
        if request.method == 'GET':
            return render_template('setup.html')
        submitted = request.form.get('code', '')
        if (not submitted.isascii() or not secrets.compare_digest(submitted, token)
                or request.headers.get('Origin') not in (None, request.host_url.rstrip('/'))):
            return render_template('setup.html', error='Invalid setup code or origin.'), 403
        password = request.form.get('password', '')
        if password != request.form.get('confirm'):
            return render_template('setup.html', error='Passwords do not match.'), 400
        try:
            ManagementConfig.initialize(path, password)
        except FileExistsError:
            return render_template('setup.html', already=True), 409
        except (OSError, ValueError):
            return render_template('setup.html', error='Use a 12–256 character password and a private writable configuration directory.'), 400
        return render_template('setup.html', complete=True)

    @app.after_request
    def headers(response):
        response.headers['Cache-Control'] = 'no-store'
        # Keep the browser's Origin on same-origin form submissions for CSRF checks.
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Content-Security-Policy'] = "default-src 'self'; object-src 'none'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
        return response

    return app
