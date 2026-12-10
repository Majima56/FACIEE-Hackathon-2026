"""Validate the existing Arduino JSON contract before admitting it to UI state."""

import math
import re


def _number(value, low, high):
    if type(value) not in (float, int) or not low <= value <= high or not math.isfinite(value):
        raise ValueError("Numeric reading outside its allowed range")
    return value


def _flag(value):
    if type(value) is not int or value not in (0, 1):
        raise ValueError("Expected a binary integer")
    return bool(value)


def readings_from_event(event):
    """Normalize updates or raise ValueError. Limits are not safety thresholds.

    RFID identifiers are checked but never copied into dashboard state.
    """
    if not isinstance(event, dict):
        raise ValueError("Expected an event object")
    timestamp = event.get("ts")
    if type(timestamp) is not int or not 0 <= timestamp <= 0xFFFFFFFF:
        raise ValueError("Invalid Arduino uptime")
    if 'sample_ts' in event and (type(event['sample_ts']) is not int or not 0 <= event['sample_ts'] <= 0xFFFFFFFF):
        raise ValueError('Invalid sample uptime')
    kind = event.get("type")
    try:
        if kind == "boot":
            return {}
        if kind == "dht":
            if "error" in event:
                if type(event["error"]) is not int or event["error"] != 1:
                    raise ValueError("Invalid DHT error flag")
                return {"temperature": None, "humidity": None}
            return {"temperature": _number(event["temp"], -40, 80),
                    "humidity": _number(event["hum"], 0, 100)}
        if kind == "gas":
            raw = event["raw"]
            if type(raw) is not int or not 0 <= raw <= 1023:
                raise ValueError("Invalid ADC reading")
            return {"gas_raw": raw}
        if kind == "pir":
            return {"motion": _flag(event["motion"])}
        if kind == "relay":
            return {"relay_on": _flag(event["on"])}
        if kind == "rfid":
            uid = event["uid"]
            if not isinstance(uid, str) or not re.fullmatch(r"(?:[0-9A-Fa-f]{2}){4,10}", uid):
                raise ValueError("Invalid RFID UID")
            return {"rfid_seen": True}
        if kind == "ack" and event.get("cmd") in ("PING", "ENROLL"):
            return {}
    except KeyError as exc:
        raise ValueError("Missing event field") from exc
    raise ValueError("Unsupported event")
