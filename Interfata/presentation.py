"""Shared display labels for server rendering and modern browser updates."""

STATUS = {
    "unavailable": "No data", "current": "Current", "stale": "Stale",
    "disconnected": "Disconnected", "waiting": "Waiting for data",
    "error": "Read error", "last_reported": "Last reported",
    "starting": "Starting",
}


def _age(seconds):
    if seconds is None:
        return "No reading received"
    if seconds < 1:
        return "Received just now"
    if seconds < 60:
        return f"Received {int(seconds)} s ago"
    if seconds < 3600:
        return f"Received {int(seconds // 60)} min ago"
    return f"Received {int(seconds // 3600)} h ago"


def _card(key, title, value, unit, status, detail, age):
    return {"id": key, "title": title, "value": value, "unit": unit,
            "status": status, "status_label": STATUS[status],
            "detail": detail, "age": _age(age)}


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
            detail += f" · Pi correction {reading['correction']:+g}"
        if key == 'gas_raw' and value is not None and snapshot.get('calibration', {}).get('gas_reference') is not None:
            reference = snapshot['calibration']['gas_reference']
            detail += f' · reference {reference} ADC · difference {value - reference:+d}'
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
         " · ".join(s["label"] for s in hands) if hands else "None detected",
         " · ".join(f'{s["confidence"]:.0%} confidence' for s in hands) if hands else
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
            card['status_label'] = 'Processing error'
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
                     f"Experimental {gas['required_samples']}-sample rule · high {gas['high_threshold']} / reset {gas['low_threshold']} ADC · no calibrated safety claim", None)
        item['age'] = 'Distinct sample timestamps required' if not gas['sample_timing_known'] else f"High streak: {gas['high_streak']}"
        item['attention'] = gas['latched']
        derived_cards.append(item)
        motion = software['motion_context']
        value = ('Unknown' if not motion['fresh'] else 'Motion + recent card' if motion['motion_with_card_activity'] else
                 'Motion' if motion['present'] else 'No motion')
        item = _card('motion_context', 'Motion context', value, '', 'current' if motion['fresh'] else 'unavailable',
                     'PIR and recent card activity · coincidence is not identity or access authorization', None)
        item['age'] = 'Recent input required'
        derived_cards.append(item)

    return {"demo": snapshot["demo"], "generated_at": snapshot["generated_at"],
            "sensor_source": ('Simulated sensors' if snapshot['demo'] else
                              'Wireless Arduino · IoT' if snapshot['sensor_source'] == 'iot' else
                              'Sensor acquisition disabled' if snapshot['sensor_source'] == 'disabled' else
                              'Arduino · USB serial'),
            "link_status": snapshot["link"]["status"],
            "link_label": STATUS[snapshot["link"]["status"]],
            "link_message": snapshot['link'].get('message'),
            "vision_label": 'Processing error' if vision['status'] == 'error' else STATUS[vision["status"]],
            "vision_source": vision["source"] or "No camera worker connected",
            "sensor_cards": sensor_cards, "vision_cards": vision_cards, 'derived_cards': derived_cards}
