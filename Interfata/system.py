"""One cached readiness view used by the dashboard and system workspace."""

from Interfata.localization import translate as _


def system_view(snapshot, control=None):
    control = control or {'configured': False, 'firmware': None, 'pending': False}
    transport = snapshot.get('transport', {})
    source = snapshot['sensor_source']
    diagnostic = transport.get('condition') == 'diagnostic'
    current = snapshot['sensors']['gas_raw']['status'] == 'current'
    if snapshot['demo']:
        stage, title = 'demo', 'Simulation is running'
        detail = 'Values are simulated. Device configuration and card enrollment require a live IoT source.'
    elif source == 'disabled':
        stage, title = 'setup', 'Select a sensor source'
        detail = 'The application has no sensor acquisition configured. Connect it to the installed IoT gateway.'
    elif source == 'iot' and not transport.get('available', False):
        stage, title = 'offline', 'IoT service is unavailable'
        detail = 'The application cannot read the local gateway yet. Check the service and backend account permissions.'
    elif source == 'iot' and not transport.get('broker_connected', False):
        stage, title = 'offline', 'Gateway is waiting for its broker'
        detail = 'The local service is reachable, but its broker connection is not ready.'
    elif diagnostic:
        stage, title = 'firmware', 'Sensor firmware is required'
        detail = 'The Arduino is sending connection-test messages, without measurements. Install the sensor application with the existing paired keys.'
    elif transport.get('condition') in ('invalid', 'incompatible', 'clock_error'):
        stage, title = 'degraded', 'Device reports need attention'
        detail = snapshot['link'].get('message') or 'The latest report could not be accepted as sensor data.'
    elif transport.get('condition') in ('old_session', 'retained'):
        stage, title = 'waiting', 'Waiting for a live sensor report'
        detail = snapshot['link'].get('message') or 'Cached data does not establish a live device state.'
    elif (source == 'iot' and transport.get('telemetry_age_seconds') is not None
          and transport['telemetry_age_seconds'] > snapshot['freshness_limits']['link']):
        stage, title = 'stale', 'No recent measurements from Arduino'
        detail = 'The Pi is connected to its broker, but the last Arduino measurement packet is old. Check the Arduino power and wireless connection.'
    elif snapshot['link']['status'] == 'stale':
        stage, title = 'stale', 'Sensor updates have stopped'
        detail = 'The displayed values are older reports. Check device communication before relying on them.'
    elif snapshot['link']['status'] == 'disconnected':
        stage, title = 'offline', 'Sensor source is disconnected'
        detail = 'Acquisition is not connected. Retained values are not live readings.'
    elif not current:
        stage, title = 'waiting', 'Waiting for sensor measurements'
        detail = snapshot['link'].get('message') or 'The transport is available, but complete sensor operation has not been established.'
    elif snapshot['sensors']['temperature']['status'] == 'error':
        stage, title = 'degraded', 'Sensor reports include a DHT read error'
        detail = 'Other readings are available. Check the temperature/humidity sensor and its wiring.'
    else:
        stage, title = 'receiving', 'Sensor measurements are arriving'
        detail = 'Recent measurements are available. Reported relay state is not physical feedback.'
    firmware = control.get('firmware')
    steps = [
        {'id': 'caretaker', 'label': 'Caretaker access', 'status': 'Configured' if control['configured'] else 'Not configured',
         'detail': 'Password-protected controls are available.' if control['configured'] else 'Real readings and changes require caretaker setup and authentication.'},
        {'id': 'source', 'label': 'Sensor source', 'status': {'iot': 'IoT gateway', 'serial': 'USB serial', 'demo': 'Simulation', 'disabled': 'Not selected'}.get(source, source),
         'detail': 'Acquisition is independent of page refreshes.'},
        {'id': 'firmware', 'label': 'Device firmware', 'status': 'Connection test only' if diagnostic else firmware or 'Not confirmed',
         'detail': 'A matching device reply establishes supported settings; connectivity alone does not.'},
        {'id': 'measurements', 'label': 'Measurements', 'status': 'Recent gas sample received' if current else 'No recent gas sample',
         'detail': 'Inspect individual sensor status and age below; this does not verify every peripheral.'}]
    packet_age = transport.get('telemetry_age_seconds')
    return {'stage': stage, 'title': _(title), 'detail': _(detail), 'diagnostic_firmware': diagnostic,
            'telemetry_age_seconds': transport.get('telemetry_age_seconds'),
            'packet_age_label': '' if packet_age is None else _('Last measurement packet at the Pi: {seconds} s ago', seconds=packet_age),
            'steps': [dict(id=step['id'], label=_(step['label']), status=_(step['status']), detail=_(step['detail']))
                      for step in steps],
            'management_configured': control['configured'], 'device_pending': control.get('pending', False)}
