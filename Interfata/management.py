"""Password-protected ordinary HTML management forms, no hardware work in HTTP."""
import sqlite3

from Interfata.localization import translate
from flask import abort, Blueprint, g, redirect, render_template, request, Response, url_for, send_file
from actions.outputs import DEFAULT_PINS, FLASH_HALF_PERIOD_MS, LIGHT_ALERT_EVENTS
from core.firmware import TARGETS, firmware_bundle, source_package
from policies.care import DETECTORS
from core.notifications import EVENT_IMPORTANCE, EVENT_TITLES, public_settings
from sensors.gestures import EMERGENCY_CHOICES, GESTURE_LABELS
from Interfata.system import system_view
from Interfata.presentation import dashboard_view
from Interfata.access import access_connection_allowed, validate_form
from Interfata.auth import resolve_identity

OPERATION_LABELS = {'idle': 'No request pending', 'queued': 'Queued', 'sending': 'Sending',
                    'broker_accepted': 'Accepted by broker', 'confirmed': 'Confirmed by Arduino',
                    'confirmed_unsaved': 'Applied but not saved', 'not_sent': 'Not sent',
                    'unknown': 'Delivery unknown', 'timed_out': 'Reply timed out',
                    'interrupted': 'Interrupted by disconnect', 'rejected': 'Rejected by device',
                    'mismatch': 'Unexpected reply'}
OPERATION_LABELS['canceled'] = 'Canceled'
FIRMWARE_ERRORS = {'password': 'Incorrect caretaker password. Nothing was downloaded.',
                   'limited': 'Too many failed logins. Retry in one minute.',
                   'missing': 'No firmware credentials are stored on the Pi yet.',
                   'invalid': 'The stored firmware credentials are unusable. Store them again on the Pi.',
                   'os': 'Choose an operating system.'}


def register_management(app, state, manager, feed=None):
    blueprint = Blueprint('management', __name__)

    @blueprint.before_request
    def authorize():
        if manager is None:
            return render_template('management_unconfigured.html'), 503
        # Never trust forwarding headers to turn plain remote HTTP into HTTPS.
        if not access_connection_allowed():
            return Response(translate('Management requires HTTPS or a localhost connection (for example an SSH tunnel).'), status=403)
        outcome, identity = resolve_identity(manager, app.extensions['sessions'], scope='admin')
        if outcome == 'limited':
            return Response(translate('Too many failed logins. Retry in one minute.'), status=429, headers={'Retry-After': '60'})
        if outcome != 'ok':
            return Response(translate('Caretaker login required.'), status=401,
                            headers={'WWW-Authenticate': 'Basic realm="Smart home management", charset="UTF-8"'})
        if request.method == 'POST':
            validate_form(manager.config.csrf)

    def workspace(section):
        error = None
        notices = {'calibration': 'Reference corrections saved on the Pi.',
                   'check': 'Device check queued. The result appears when the Arduino replies.',
                   'intervals': 'Sampling change queued. Values are applied only after device confirmation.',
                   'enroll': 'Enrollment requested. Wait for the reader to be ready before scanning.',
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
                return redirect(url_for(target, view=request.args.get('view'), lang=request.args.get('lang'), notice=action), code=303)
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
                               system=system_view(snapshot, manager.system_snapshot(snapshot)), section=section,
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
                operation = request.form.get('operation')
                manager.request_household_action(operation)
            except ValueError as exc:
                error = str(exc)
            else:
                return redirect(url_for('management.security', view=request.args.get('view'), lang=request.args.get('lang'),
                                        notice='emergency' if operation == 'emergency' else None), code=303)
        notice = manager.emergency_message() if request.args.get('notice') == 'emergency' else None
        return render_template('security.html', home=manager.home.snapshot() if manager.home else None,
                               csrf=manager.config.csrf, error=error, notice=notice), 400 if error else 200

    def redirect_notice(endpoint, notice):
        return redirect(url_for(endpoint, view=request.args.get('view'), lang=request.args.get('lang'),
                                notice=notice), code=303)

    @blueprint.route('/manage/automation', methods=['GET', 'POST'])
    def automation():
        error = None
        if request.method == 'POST':
            try:
                if request.form.get('action') != 'automation':
                    raise ValueError('Unknown automation action')
                manager.save_automation(request.form)
            except ValueError as exc:
                error = str(exc)
            except sqlite3.Error:
                return Response(translate('Management storage unavailable. No success is confirmed.'), status=503)
            else:
                return redirect_notice('management.automation', 'saved')
        try:
            settings = manager.automation_settings()
        except (sqlite3.Error, ValueError):
            return Response(translate('Management storage unavailable.'), status=503)
        if error:
            # Re-display what was submitted so the caretaker can correct it.
            settings = dict(settings, **{k: v for k, v in request.form.items() if k in settings})
            for key in ('thermostat_enabled', 'away_requires_alarm', 'lights_enabled', 'gestures_enabled'):
                settings[key] = request.form.get(key) == 'on'
        notice = 'Automation settings saved. They apply at the next policy evaluation.' if request.args.get('notice') == 'saved' else None
        return render_template('automation.html', settings=settings,
                               home=manager.home.snapshot() if manager.home else None,
                               emergency_choices=EMERGENCY_CHOICES, gesture_labels=GESTURE_LABELS,
                               csrf=manager.config.csrf, error=error, notice=notice), 400 if error else 200

    @blueprint.route('/manage/notifications', methods=['GET', 'POST'])
    def notifications():
        error = None
        if request.method == 'POST':
            action = request.form.get('action')
            try:
                if action == 'notifications':
                    manager.save_notifications(request.form)
                elif action == 'test_notification':
                    manager.test_notification()
                else:
                    raise ValueError('Unknown notification action')
            except ValueError as exc:
                error = str(exc)
            except sqlite3.Error:
                return Response(translate('Management storage unavailable. No success is confirmed.'), status=503)
            else:
                return redirect_notice('management.notifications', 'test' if action == 'test_notification' else 'saved')
        notices = {'saved': 'Contact settings saved on the Pi.',
                   'test': 'Test notification queued. Refresh to see the delivery result.'}
        return render_template('notifications.html', settings=public_settings(manager.notification_settings()),
                               status=manager.notifier.snapshot() if manager.notifier else None,
                               worker_running=bool(manager.notifier and manager.notifier.is_alive()),
                               events=[(kind, EVENT_TITLES[kind], importance) for kind, importance in EVENT_IMPORTANCE.items()],
                               csrf=manager.config.csrf, error=error,
                               notice=notices.get(request.args.get('notice'))), 400 if error else 200

    @blueprint.route('/manage/care', methods=['GET', 'POST'])
    def care():
        error = None
        if request.method == 'POST':
            try:
                if request.form.get('action') != 'care':
                    raise ValueError('Unknown care action')
                manager.save_care(request.form)
            except ValueError as exc:
                error = str(exc)
            except sqlite3.Error:
                return Response(translate('Management storage unavailable. No success is confirmed.'), status=503)
            else:
                return redirect_notice('management.care', 'saved')
        try:
            settings = manager.care_settings()
        except sqlite3.Error:
            return Response(translate('Management storage unavailable.'), status=503)
        if error:
            settings = dict(settings, **{k: v for k, v in request.form.items() if k in settings})
            for detector in DETECTORS:
                settings[f'{detector}_enabled'] = request.form.get(f'{detector}_enabled') == 'on'
        home = manager.home
        status = home.care_status() if home is not None else None
        capabilities = dict(home.vision_capabilities) if home is not None else {'face': False, 'rhythm': False}
        notice = 'Care alert settings saved. They apply immediately.' if request.args.get('notice') == 'saved' else None
        return render_template('care.html', settings=settings, status=status, capabilities=capabilities,
                               detectors=DETECTORS, csrf=manager.config.csrf, error=error,
                               notice=notice), 400 if error else 200

    @blueprint.route('/manage/outputs', methods=['GET', 'POST'])
    def outputs():
        error = None
        if request.method == 'POST':
            action = request.form.get('action')
            try:
                if action == 'add_module':
                    manager.add_module(request.form.get('module'))
                elif action == 'remove_module':
                    manager.remove_module(request.form.get('module'))
                elif action == 'save_output':
                    manager.save_output(request.form)
                elif action == 'delete_output':
                    manager.delete_output(request.form.get('id'))
                elif action == 'light_alert':
                    manager.save_light_alert(request.form)
                elif action == 'test_output':
                    manager.test_output(request.form.get('id'), request.form.get('test'))
                else:
                    raise ValueError('Unknown output action')
            except ValueError as exc:
                error = str(exc)
            except sqlite3.Error:
                return Response(translate('Management storage unavailable. No success is confirmed.'), status=503)
            else:
                return redirect_notice('management.outputs', 'test' if action == 'test_output' else 'saved')
        controller = manager.outputs
        try:
            live = controller.snapshot() if controller is not None else None
            settings = live['settings'] if live else manager.output_settings()
        except (sqlite3.Error, ValueError):
            return Response(translate('Management storage unavailable.'), status=503)
        editing = next((o for o in settings['outputs'] if o['id'] == request.args.get('edit')), None)
        if error and request.form.get('action') == 'save_output':
            # Re-display the submitted output so the caretaker can correct it.
            editing = {key: request.form.get(key) for key in ('id', 'name', 'kind', 'module', 'pin', 'open_ms')}
            editing.update({flag: request.form.get(flag) == 'on'
                            for flag in ('enabled', 'interior', 'console', 'card', 'motion', 'automatic', 'alert')})
            try:
                editing['pin'] = int(editing['pin'])
            except (TypeError, ValueError):
                editing['pin'] = None
        notices = {'saved': 'Output settings saved. They apply immediately.',
                   'test': 'Test command queued. Refresh to see whether the Arduino confirmed it.'}
        return render_template('outputs.html', settings=settings, live=live, editing=editing,
                               pins=DEFAULT_PINS, alert_events=[(kind, EVENT_TITLES.get(kind, kind)) for kind in LIGHT_ALERT_EVENTS],
                               flash_hz='{:g}'.format(1000 / (2 * FLASH_HALF_PERIOD_MS)), csrf=manager.config.csrf,
                               error=error, notice=notices.get(request.args.get('notice'))), 400 if error else 200

    @blueprint.get('/manage/vision')
    def vision():
        snapshot = state.snapshot()
        return render_template('vision.html', dashboard=dashboard_view(snapshot), camera=feed is not None)

    @blueprint.get('/manage/vision/live')
    def vision_live():
        """Detection cards plus the newest analysed frame's id and markers (no image)."""
        view = dashboard_view(state.snapshot())
        frame = None
        if feed is not None:
            feed.request()
            latest = feed.latest()
            if latest is not None:
                overlay = latest.overlay
                frame = {'sequence': latest.sequence, 'age_seconds': round(feed.age(latest), 1),
                         'url': url_for('management.vision_frame', seq=latest.sequence),
                         'fall': overlay.get('fall'), 'people': overlay.get('people', []),
                         'hands': [dict(hand, label=translate(hand.get('label', ''))) for hand in overlay.get('hands', [])]}
        return {'camera': feed is not None, 'frame': frame, 'cards': view['vision_cards'],
                'vision_label': view['vision_label'], 'vision_source': view['vision_source']}

    @blueprint.get('/manage/vision/frame.jpg')
    def vision_frame():
        raw = request.args.get('seq', '')
        if feed is None or not raw.isascii() or not raw.isdigit() or len(raw) > 12:
            abort(404)
        frame = feed.frame(int(raw))
        if frame is None:
            abort(404)
        return Response(frame.jpeg, mimetype='image/jpeg', headers={'Cache-Control': 'no-store, private'})

    @blueprint.route('/manage/firmware/source', methods=['GET', 'POST'])
    def firmware():
        language = getattr(g, 'language', 'ro')
        if request.method == 'POST':
            # With credentials: POST + CSRF + the caretaker password again; recorded in History.
            target = request.form.get('os')
            try:
                if target not in TARGETS:
                    raise ValueError('os')
                credentials = manager.firmware_credentials(request.form.get('password', ''), target)
            except ValueError as exc:
                code = str(exc) if str(exc) in FIRMWARE_ERRORS else 'invalid'
                return redirect(url_for('system', view=request.args.get('view'), lang=request.args.get('lang'),
                                        firmware_error=code), code=303)
            name = f'hearth-berry-arduino-{target}-with-credentials.zip'
        else:
            target, credentials = request.args.get('os'), None
            if target is not None and target not in TARGETS:
                abort(404)
            name = f'hearth-berry-arduino-{target}.zip' if target else 'hearth-berry-arduino-source.zip'
        try:
            package = (firmware_bundle(target, credentials=credentials, language=language) if target
                       else source_package())
        except (OSError, ValueError):
            return Response(translate('Canonical firmware sources are not installed with this application. Use the complete project checkout.'), status=503)
        response = send_file(package, mimetype='application/zip', as_attachment=True, download_name=name, max_age=0)
        response.headers['Cache-Control'] = 'no-store, private'
        return response

    app.register_blueprint(blueprint)
