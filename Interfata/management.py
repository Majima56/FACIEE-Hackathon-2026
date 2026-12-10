"""Password-protected ordinary HTML management forms, no hardware work in HTTP."""
import sqlite3

from flask import abort, Blueprint, redirect, render_template, request, Response, url_for, send_file
from core.firmware import source_package
from Interfata.system import system_view
from Interfata.presentation import dashboard_view
from Interfata.access import secure_connection, validate_form

OPERATION_LABELS = {'idle': 'No request pending', 'queued': 'Queued', 'sending': 'Sending',
                    'broker_accepted': 'Accepted by broker', 'confirmed': 'Confirmed by Arduino',
                    'confirmed_unsaved': 'Applied but not saved', 'not_sent': 'Not sent',
                    'unknown': 'Delivery unknown', 'timed_out': 'Reply timed out',
                    'interrupted': 'Interrupted by disconnect', 'rejected': 'Rejected by device',
                    'mismatch': 'Unexpected reply'}
OPERATION_LABELS['canceled'] = 'Canceled'


def register_management(app, state, manager):
    blueprint = Blueprint('management', __name__)

    @blueprint.before_request
    def authorize():
        if manager is None:
            return render_template('management_unconfigured.html'), 503
        # Never trust forwarding headers to turn plain remote HTTP into HTTPS.
        if not secure_connection():
            return Response('Management requires HTTPS or a localhost connection (for example an SSH tunnel).', status=403)
        credentials = request.authorization
        outcome = manager.authenticate(credentials.username if credentials else None,
                                       credentials.password if credentials else None)
        if outcome == 'limited':
            return Response('Too many failed logins. Retry in one minute.', status=429, headers={'Retry-After': '60'})
        if outcome != 'ok':
            return Response('Administrator login required.', status=401,
                            headers={'WWW-Authenticate': 'Basic realm="Smart home management", charset="UTF-8"'})
        if request.method == 'POST':
            validate_form(manager.config.csrf)

    def workspace(section):
        error = None
        notices = {'calibration': 'Reference corrections saved on the Pi.',
                   'check': 'Device check queued. The result appears when the Arduino replies.',
                   'intervals': 'Sampling change queued. Values are applied only after device confirmation.',
                   'enroll': 'Enrollment started. Scan the card within 60 seconds, then refresh.',
                   'cancel_enrollment': 'Enrollment canceled.', 'update_card': 'Card registration updated.',
                   'delete_card': 'Card registration deleted.'}
        notices['set_card_pin'] = 'Resident PIN saved. Scan the card again before signing into the resident console.'
        if request.method == 'POST':
            try:
                action = request.form.get('action')
                if action == 'calibration':
                    manager.save_calibration(request.form)
                elif action == 'check':
                    manager.check_device()
                elif action == 'intervals':
                    manager.set_intervals(request.form)
                elif action == 'enroll':
                    manager.enroll(request.form.get('label'), request.form.get('role'))
                elif action == 'cancel_enrollment':
                    manager.cancel_enrollment()
                elif action in ('update_card', 'delete_card', 'set_card_pin'):
                    raw_id = request.form.get('card_id', '')
                    if not raw_id.isascii() or not raw_id.isdigit() or not 1 <= len(raw_id) <= 10:
                        raise ValueError('Invalid card entry')
                    card_id = int(raw_id)
                    if action == 'update_card':
                        manager.update_card(card_id, request.form.get('label'), request.form.get('role'))
                    elif action == 'set_card_pin':
                        manager.set_card_pin(card_id, request.form.get('pin'))
                    elif request.form.get('confirm_delete') == 'yes':
                        manager.delete_card(card_id)
                    else:
                        raise ValueError('Confirm card deletion using the checkbox')
                else:
                    raise ValueError('Unknown management action')
            except ValueError as exc:
                error = str(exc)
            except sqlite3.Error:
                return Response('Management storage unavailable. No success is confirmed.', status=503)
            else:
                target = ('management.sensors' if action in ('calibration', 'intervals') else
                          'management.index' if action == 'check' else 'management.cards')
                return redirect(url_for(target, view=request.args.get('view'), notice=action), code=303)
        try:
            view = manager.snapshot()
        except sqlite3.Error:
            return Response('Management storage unavailable.', status=503)
        snapshot = state.snapshot()
        titles = {'device': ('Device connection', 'Check the connected Arduino and follow its confirmed state.'),
                  'sensors': ('Sensor configuration', 'Compare reference measurements and set acquisition intervals.'),
                  'cards': ('RFID cards', 'Register a new card, assign its role, or remove an old registration.')}
        return render_template('management.html', management=view, snapshot=snapshot,
                               dashboard=dashboard_view(snapshot),
                               raw_dashboard=dashboard_view(snapshot, corrected=False),
                               operation_label=OPERATION_LABELS[view['operation']['status']],
                               system=system_view(snapshot, manager.system_snapshot()), section=section,
                               page_title=titles[section][0], page_intro=titles[section][1],
                               notice=notices.get(request.args.get('notice')),
                               csrf=manager.config.csrf, error=error), 400 if error else 200

    @blueprint.route('/manage', methods=['GET', 'POST'])
    def index():
        return workspace('device')

    @blueprint.route('/manage/sensors', methods=['GET', 'POST'])
    def sensors():
        return workspace('sensors')

    @blueprint.route('/manage/cards', methods=['GET', 'POST'])
    def cards():
        return workspace('cards')

    @blueprint.route('/manage/security', methods=['GET', 'POST'])
    def security():
        error = None
        if request.method == 'POST':
            try:
                if request.form.get('action') != 'household':
                    raise ValueError('Unknown household action')
                manager.request_household_action(request.form.get('operation'))
            except ValueError as exc:
                error = str(exc)
            else:
                return redirect(url_for('management.security', view=request.args.get('view')), code=303)
        return render_template('security.html', home=manager.home.snapshot() if manager.home else None,
                               csrf=manager.config.csrf, error=error), 400 if error else 200

    @blueprint.get('/manage/firmware/source')
    def firmware():
        try:
            package = source_package()
        except (OSError, ValueError):
            return Response('Canonical firmware sources are not installed with this application. Use the complete project checkout.', status=503)
        return send_file(package, mimetype='application/zip', as_attachment=True,
                         download_name='hearth-arduino-source.zip', max_age=0)

    app.register_blueprint(blueprint)
