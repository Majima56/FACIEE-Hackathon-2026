"""Resident card-plus-PIN console. Hardware actions remain unmapped."""
from flask import Blueprint, g, redirect, render_template, request, Response, url_for
from Interfata.access import secure_connection, validate_form


def register_console(app, state, manager):
    blueprint = Blueprint('console', __name__)

    @blueprint.before_request
    def authorize():
        if manager is None:
            return render_template('management_unconfigured.html'), 503
        if not secure_connection():
            return Response('Console access requires HTTPS or localhost/SSH forwarding.', status=403)
        if request.endpoint == 'console.start':
            return None
        credentials = request.authorization
        client = str(request.remote_addr) + '|' + request.user_agent.string[:256]
        outcome, resident = manager.residents.authenticate(credentials.username if credentials else None,
                                                          credentials.password if credentials else None, client)
        if outcome != 'ok':
            response = app.make_response((render_template('console_login.html', login_error=outcome),
                                          429 if outcome == 'limited' else 401))
            if outcome == 'limited':
                response.headers['Retry-After'] = '60'
            else:
                response.headers['WWW-Authenticate'] = 'Basic realm="Resident card and PIN", charset="UTF-8"'
            return response
        g.resident = resident
        if request.method == 'POST':
            validate_form(manager.residents.csrf(resident))

    @blueprint.get('/console')
    def start():
        return render_template('console_login.html', login_error=None)

    @blueprint.route('/console/account', methods=['GET', 'POST'])
    def account():
        error = None
        message = None
        resident = g.resident
        if request.method == 'POST':
            try:
                action = request.form.get('action')
                if action == 'logout':
                    manager.residents.revoke(resident.card_id)
                    return redirect(url_for('console.start', view=request.args.get('view')), code=303)
                if action == 'pin':
                    if request.form.get('pin') != request.form.get('confirm_pin'):
                        raise ValueError('The new PIN entries do not match')
                    manager.set_card_pin(resident.card_id, request.form.get('pin'))
                    return render_template('console_login.html', login_error='pin_changed')
                if action not in ('arm', 'disarm', 'door', 'reset_gas'):
                    raise ValueError('This operation is not part of the resident console')
                if manager.home is None or state.source == 'disabled':
                    raise ValueError('The household policy worker is not running')
                manager.home.request(action, role=resident.role, verified=True)
                message = 'Request queued. Refresh to see the policy result; no physical door or siren output is configured.'
            except ValueError as exc:
                error = str(exc)
        home = manager.home.snapshot() if manager.home else None
        return render_template('console.html', resident=resident, home=home,
                               csrf=manager.residents.csrf(resident), error=error, message=message), 400 if error else 200

    app.register_blueprint(blueprint)
