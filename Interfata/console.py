"""Resident card-plus-PIN console. Hardware actions remain unmapped."""
from flask import Blueprint, g, redirect, render_template, request, Response, url_for
from Interfata.access import validate_form
from Interfata.auth import resolve_identity, COOKIE_NAME


def register_console(app, state, manager):
    blueprint = Blueprint('console', __name__)

    @blueprint.before_request
    def authorize():
        if manager is None:
            return render_template('management_unconfigured.html'), 503
        if request.endpoint == 'console.start':
            return None
        outcome, identity = resolve_identity(manager, app.extensions['sessions'], scope='resident')
        resident = identity.resident if identity else None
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
                    app.extensions['sessions'].revoke_resident(resident.card_id)
                    response = redirect(url_for('console.start', view=request.args.get('view'), lang=request.args.get('lang')), code=303)
                    response.delete_cookie(COOKIE_NAME, path='/')
                    return response
                if action == 'pin':
                    if request.form.get('pin') != request.form.get('confirm_pin'):
                        raise ValueError('The new PIN entries do not match')
                    manager.set_card_pin(resident.card_id, request.form.get('pin'))
                    app.extensions['sessions'].revoke_resident(resident.card_id)
                    return render_template('console_login.html', login_error='pin_changed')
                if action not in ('arm', 'disarm', 'door', 'reset_gas', 'emergency', 'acknowledge',
                                  'lights_on', 'lights_off'):
                    raise ValueError('This operation is not part of the resident console')
                if manager.home is None or (state.source == 'disabled' and action != 'emergency'):
                    raise ValueError('The household policy worker is not running')
                manager.home.request(action, role=resident.role, verified=True)
                message = (manager.emergency_message() if action == 'emergency' else
                           'Request queued. Refresh to see the policy result; no physical door or siren output is configured.')
            except ValueError as exc:
                error = str(exc)
        home = manager.home.snapshot() if manager.home else None
        return render_template('console.html', resident=resident, home=home,
                               csrf=manager.residents.csrf(resident), error=error, message=message), 400 if error else 200

    app.register_blueprint(blueprint)
