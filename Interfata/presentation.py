"""Shared display labels for server rendering and modern browser updates."""

from Interfata.localization import translate as _

STATUS = {
    "unavailable": "No data", "current": "Current", "stale": "Stale",
    "disconnected": "Disconnected", "waiting": "Waiting for data",
    "error": "Read error", "last_reported": "Last reported",
    "starting": "Starting",
}


def _age(seconds):
    if seconds is None:
        return _("No reading received")
    if seconds < 1:
        return _("Received just now")
    if seconds < 60:
        return _("Received {count} s ago", count=int(seconds))
    if seconds < 3600:
        return _("Received {count} min ago", count=int(seconds // 60))
    return _("Received {count} h ago", count=int(seconds // 3600))


def _card(key, title, value, unit, status, detail, age):
    return {"id": key, "title": _(title), "value": _(value), "unit": unit,
            "status": status, "status_label": _(STATUS[status]),
            "detail": _(detail), "age": _age(age)}


ALARM_LABELS = {'disarmed': 'Disarmed', 'arming': 'Arming', 'armed': 'Armed', 'alarm': 'Alarm triggered'}
OCCUPANCY_LABELS = {'occupied': 'Someone is home', 'empty': 'Nobody home', 'unknown': 'Unknown'}
THERMOSTAT_LABELS = {'idle': 'Idle', 'heating': 'Heating', 'cooling': 'Ventilation / window'}
EMERGENCY_SOURCES = {'gesture': 'hand signal to the camera', 'resident': 'resident console',
                     'administrator': 'caretaker'}


def _household_cards(software):
    """Policy states that previously existed only in code, as read-only cards."""
    cards = []
    if 'emergency' not in software:
        return cards
    emergency = software['emergency']
    if emergency['active']:
        item = _card('emergency', 'Emergency signal', 'Help requested', '', 'error',
                     _('Source: {source}. Contacts were notified if configured. Check on the resident and acknowledge in the console.',
                       source=_(EMERGENCY_SOURCES.get(emergency['source'], emergency['source']))),
                     emergency['age_seconds'])
        item['status_label'] = _('Attention')
    else:
        item = _card('emergency', 'Emergency signal', 'No active request', '', 'current',
                     'Hand signal, console button or caretaker request', None)
        item['age'] = _('Alerts go to the configured webhook and e-mail')
    item['attention'] = emergency['active']
    cards.append(item)

    alarm = software['alarm']
    item = _card('household_alarm', 'Logical alarm', ALARM_LABELS.get(alarm['state'], alarm['state']), '',
                 'error' if alarm['state'] == 'alarm' else 'current' if alarm['input_known'] else 'stale',
                 'Software alarm state · no siren output configured', None)
    item['age'] = _('Motion input known' if alarm['input_known'] else 'Motion input unknown or stale')
    item['attention'] = alarm['state'] == 'alarm'
    if item['attention']:
        item['status_label'] = _('Attention')
    cards.append(item)

    occupancy = software['occupancy']
    item = _card('occupancy', 'Presence at home', OCCUPANCY_LABELS[occupancy['state']], '',
                 'unavailable' if occupancy['state'] == 'unknown' else 'current', occupancy['reason'], None)
    item['age'] = _('Occupancy window: {minutes} min', minutes=occupancy['window_minutes'])
    cards.append(item)

    thermostat = software['thermostat']
    value = THERMOSTAT_LABELS[thermostat['mode']] if thermostat['enabled'] else 'Disabled'
    item = _card('thermostat', 'Thermostat', value, '', 'current' if thermostat['enabled'] else 'unavailable',
                 _(thermostat['reason'], **thermostat['values']), None)
    item['age'] = _('Heat below {low:g} °C · ventilate above {high:g} °C · logical command only',
                    low=thermostat['heat_below'], high=thermostat['cool_above'])
    cards.append(item)

    lights = software['lights']
    value = 'Lights on' if lights['state'] == 'on' else 'Lights off'
    detail = ('Motion switches the lights on; inactivity or the hand gesture switches them off'
              if lights['enabled'] else 'Motion lighting is disabled')
    item = _card('lights', 'Lights', value, '', 'current' if lights['enabled'] else 'unavailable', detail, None)
    item['age'] = _('Held off until motion stops' if lights['manual_hold'] else 'Logical state · no lamp output configured')
    cards.append(item)
    return cards


def dashboard_view(snapshot, *, corrected=True):
    specs = (
        ("temperature", "Temperature", "°C", "DHT11 · ambient temperature"),
        ("humidity", "Humidity", "%", "DHT11 · relative humidity"),
        ("gas_raw", "Gas sensor", "ADC", "MQ-2 · raw 0–1023, uncalibrated"),
        ("motion", "Motion", "", "PIR · last reported state"),
        ("relay_on", "Relay", "", "Firmware-reported state · read only"),
        ("rfid_seen", "RFID reader", "", "Scan presence only · identifier hidden"),
    )
    sensor_cards = []
    for key, title, unit, detail in specs:
        reading = snapshot["sensors"][key]
        value = reading["value"]
        if corrected and key in ('temperature', 'humidity') and reading.get('correction'):
            value = reading['corrected_value']
            detail = _(detail) + " · " + _("Pi correction {offset:+g}", offset=reading["correction"])
        if key == 'gas_raw' and value is not None and snapshot.get('calibration', {}).get('gas_reference') is not None:
            reference = snapshot['calibration']['gas_reference']
            detail = _(detail) + " · " + _("reference {reference} ADC · difference {difference:+d}", reference=reference, difference=value - reference)
        if value is None:
            text = "—"
        elif key == "temperature":
            text = f"{value:.1f}"
        elif key == "humidity":
            text = f"{value:.0f}"
        elif key == "motion":
            text = "Detected" if value else "No motion"
        elif key == "relay_on":
            text = "On" if value else "Off"
        elif key == "rfid_seen":
            text = "Card scanned"
        else:
            text = str(value)
        sensor_cards.append(_card(key, title, text, unit, reading["status"], detail,
                                  reading["age_seconds"]))

    vision = snapshot["vision"]
    hands, fall, count = vision["hand_signals"], vision["possible_fall"], vision["people_count"]
    vision_cards = []
    for key, title, raw, value, detail in (
        ("hand_signals", "Hand signals", hands,
         " · ".join(_(s["label"]) for s in hands) if hands else "None detected",
         " · ".join(_("{confidence:.0%} confidence", confidence=s["confidence"]) for s in hands) if hands else
         "Recognition results from processed frames"),
        ("possible_fall", "Fall detection", fall,
         "Possible fall" if fall else "None detected", "Experimental indication · verify in person"),
        ("people_count", "People in frame", count, str(count), "Count from the last processed frame"),
    ):
        status = ('unavailable' if vision['status'] == 'current' and raw is None
                  else vision['status'])
        missing_detail = 'Not enough recent pose data' if key == 'possible_fall' else 'Detector not connected'
        unavailable_detail = vision.get('message') or missing_detail
        card = _card(key, title, "—" if raw is None else value, "", status,
                     unavailable_detail if raw is None else vision.get('message') or detail,
                     vision["age_seconds"])
        card["attention"] = key == "possible_fall" and fall is True and status == "current"
        if status == 'error':
            card['status_label'] = _('Processing error')
        vision_cards.append(card)

    derived_cards = []
    software = snapshot.get('software_sensors')
    if software:
        gas = software['gas']
        known = gas['fresh'] and gas['sample_timing_known']
        value = ('Alert latched' if gas['latched'] else 'Threshold pattern' if gas['high_pattern'] else
                 'No high pattern' if known else 'Unknown')
        status = 'error' if gas['latched'] else 'current' if known else 'unavailable'
        item = _card('gas_pattern', 'Gas ADC pattern', value, '', status,
                     _("Experimental {count}-sample rule · high {high} / reset {low} ADC · no calibrated safety claim",
                       count=gas['required_samples'], high=gas['high_threshold'], low=gas['low_threshold']), None)
        item['age'] = (_("High streak: {count}", count=gas['high_streak']) if gas['sample_timing_known']
                       else _('Distinct sample timestamps required'))
        item['attention'] = gas['latched']
        derived_cards.append(item)
        motion = software['motion_context']
        value = ('Unknown' if not motion['fresh'] else 'Motion + recent card' if motion['motion_with_card_activity'] else
                 'Motion' if motion['present'] else 'No motion')
        item = _card('motion_context', 'Motion context', value, '', 'current' if motion['fresh'] else 'unavailable',
                     'PIR and recent card activity · coincidence is not identity or access authorization', None)
        item['age'] = _('Recent input required')
        derived_cards.append(item)

    return {"demo": snapshot["demo"], "generated_at": snapshot["generated_at"],
            "sensor_source": _('Simulated sensors' if snapshot['demo'] else
                              'Wireless Arduino · IoT' if snapshot['sensor_source'] == 'iot' else
                              'Sensor acquisition disabled' if snapshot['sensor_source'] == 'disabled' else
                              'Arduino · USB serial'),
            "link_status": snapshot["link"]["status"],
            "link_label": _(STATUS[snapshot["link"]["status"]]),
            "link_message": _(snapshot['link'].get('message')),
            "vision_label": _('Processing error' if vision['status'] == 'error' else STATUS[vision["status"]]),
            "vision_source": _(vision["source"] or "No camera worker connected"),
            "sensor_cards": sensor_cards, "vision_cards": vision_cards, 'derived_cards': derived_cards,
            'household_cards': _household_cards(software) if software else []}
