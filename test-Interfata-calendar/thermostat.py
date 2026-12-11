"""Persistent, software-only thermostat schedule. No heater/relay control."""
import json
import os
import tempfile
from datetime import date

DEFAULTS = {
    "comfort_c": 21.0,
    "weekday_day_c": 18.0,
    "winter_offset_c": 2.0,
    "winter_months": [12, 1, 2],
    "weekday_start": "08:00",
    "weekday_end": "15:00",
    "overrides": {},
}


def _temperature(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 5 <= float(value) <= 35:
        raise ValueError(f"{field} must be between 5 and 35 °C")
    return round(float(value), 1)


def validate(payload, current=None):
    if not isinstance(payload, dict):
        raise ValueError("Expected a settings object")
    result = dict(current or DEFAULTS)
    for key in ("comfort_c", "weekday_day_c", "winter_offset_c"):
        if key in payload:
            if key == "winter_offset_c":
                value = payload[key]
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= float(value) <= 10:
                    raise ValueError("winter_offset_c must be between 0 and 10 °C")
                result[key] = round(float(value), 1)
            else:
                result[key] = _temperature(payload[key], key)
    if "winter_months" in payload:
        months = payload["winter_months"]
        if not isinstance(months, list) or not months or any(type(m) is not int or m < 1 or m > 12 for m in months):
            raise ValueError("winter_months must contain month numbers from 1 to 12")
        result["winter_months"] = sorted(set(months))
    if "overrides" in payload:
        overrides = payload["overrides"]
        if not isinstance(overrides, dict) or len(overrides) > 366:
            raise ValueError("overrides must be a calendar-date object with at most 366 entries")
        cleaned = {}
        for day, temp in overrides.items():
            try:
                date.fromisoformat(day)
            except (TypeError, ValueError):
                raise ValueError("Override dates must use YYYY-MM-DD")
            cleaned[day] = _temperature(temp, "override")
        result["overrides"] = cleaned
    return result


class ThermostatSettings:
    def __init__(self, path):
        self.path = path

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as handle:
                saved = json.load(handle)
            return validate(saved, DEFAULTS)
        except FileNotFoundError:
            return dict(DEFAULTS)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return dict(DEFAULTS)

    def save(self, payload):
        settings = validate(payload, self.load())
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=".thermostat-", dir=os.path.dirname(self.path))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(settings, handle, indent=2, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return settings
