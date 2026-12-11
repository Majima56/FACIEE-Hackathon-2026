"""Comfort automations: thermostat, motion lights and their validated settings.

These policies decide *logical* states only. No heater, fan, window or lamp
output is mapped in this prototype, so every intent is recorded as a requested
state, never as confirmation that a device operated. Occupancy comes from
sensor observations and is not identity or proof that a room is empty.
"""
import math

from core.contracts import ActionIntent
from sensors.gestures import EMERGENCY_CHOICES, GESTURE_LABELS, GestureSensor, SIGNAL_FOR_HELP

AUTOMATION_DEFAULTS = {
    'thermostat_enabled': True, 'heat_below': 20.0, 'cool_above': 26.0, 'hysteresis': .5,
    'occupancy_minutes': 30, 'away_requires_alarm': False,
    'lights_enabled': True, 'lights_off_minutes': 5,
    'gestures_enabled': True, 'emergency_gesture': SIGNAL_FOR_HELP, 'lights_off_gesture': 'Thumb Down',
}
TEMPERATURE_GRACE = 120   # seconds without a usable temperature before an active mode stops


def _number(values, key, low, high):
    raw = values.get(key, AUTOMATION_DEFAULTS[key])
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ValueError(f'{key} must be a number') from None
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'{key} must be between {low:g} and {high:g}')
    return round(value, 1)


def _integer(values, key, low, high):
    raw = values.get(key, AUTOMATION_DEFAULTS[key])
    if isinstance(raw, str) and raw.strip().isdigit() and len(raw.strip()) <= 4:
        raw = int(raw.strip())
    if type(raw) is not int or not low <= raw <= high:
        raise ValueError(f'{key} must be a whole number between {low} and {high}')
    return raw


def _flag(values, key, *, form):
    raw = values.get(key)
    if form:
        return raw in ('1', 'on', 'yes', True)
    raw = AUTOMATION_DEFAULTS[key] if raw is None else raw
    if type(raw) is not bool:
        raise ValueError(f'{key} must be true or false')
    return raw


def automation_settings(values=None, *, form=False):
    """Validate stored JSON (form=False) or an HTML form (unchecked boxes are absent)."""
    values = values or {}
    result = {
        'thermostat_enabled': _flag(values, 'thermostat_enabled', form=form),
        'heat_below': _number(values, 'heat_below', 5, 30),
        'cool_above': _number(values, 'cool_above', 15, 40),
        'hysteresis': _number(values, 'hysteresis', .2, 3),
        'occupancy_minutes': _integer(values, 'occupancy_minutes', 5, 240),
        'away_requires_alarm': _flag(values, 'away_requires_alarm', form=form),
        'lights_enabled': _flag(values, 'lights_enabled', form=form),
        'lights_off_minutes': _integer(values, 'lights_off_minutes', 1, 120),
        'gestures_enabled': _flag(values, 'gestures_enabled', form=form),
        'emergency_gesture': values.get('emergency_gesture', AUTOMATION_DEFAULTS['emergency_gesture']),
        'lights_off_gesture': values.get('lights_off_gesture', AUTOMATION_DEFAULTS['lights_off_gesture']),
    }
    if result['cool_above'] - result['heat_below'] < 2 * result['hysteresis'] + 1:
        raise ValueError('The cooling threshold must exceed the heating threshold by at least twice the hysteresis plus 1 °C')
    if result['emergency_gesture'] not in EMERGENCY_CHOICES:
        raise ValueError('Unknown emergency gesture')
    if result['lights_off_gesture'] not in GESTURE_LABELS + ('',):
        raise ValueError('Unknown lights-off gesture')
    GestureSensor(emergency=result['emergency_gesture'], lights_off=result['lights_off_gesture'])
    return result


class ThermostatPolicy:
    """Occupied: heat when cold, ventilate/open a window when warm. Empty: stop heating.

    Modes are 'idle', 'heating' or 'cooling'. Unknown occupancy never starts a
    new mode; an unusable temperature stops an active mode after a grace period.
    Reasons are translatable templates; their numbers travel separately.
    """

    def __init__(self):
        self.mode = 'idle'
        self.reason, self.values = 'Waiting for temperature and occupancy.', {}
        self._missing_since = None

    def _note(self, reason, **values):
        self.reason, self.values = reason, values
        return []

    def _set(self, mode, reason, **values):
        previous, self.mode = self.mode, mode
        self._note(reason, **values)
        kinds = []
        if previous == 'heating':
            kinds.append('heating_off')
        if previous == 'cooling':
            kinds.append('cooling_off')
        if mode == 'heating':
            kinds.append('heating_on')
        if mode == 'cooling':
            kinds.append('cooling_on')
        return [ActionIntent(kind, reason, values) for kind in kinds]

    def evaluate(self, temperature, occupancy, settings, now):
        if not settings['thermostat_enabled']:
            self._missing_since = None
            if self.mode != 'idle':
                return self._set('idle', 'Thermostat automation was disabled by the caretaker.')
            return self._note('Thermostat automation is disabled.')
        if temperature is None:
            if self._missing_since is None:
                self._missing_since = now
            if self.mode != 'idle' and now - self._missing_since >= TEMPERATURE_GRACE:
                return self._set('idle', 'No current temperature reading; the active thermostat mode was stopped.')
            return self._note('No current temperature reading.') if self.mode == 'idle' else []
        self._missing_since = None
        low, high, band = settings['heat_below'], settings['cool_above'], settings['hysteresis']
        values = {'temperature': temperature, 'low': low, 'high': high}
        if occupancy == 'empty':
            if self.mode == 'heating':
                return self._set('idle', 'Nobody appears to be home; heating stopped at {temperature:.1f} °C.', **values)
            if self.mode == 'cooling':
                return self._set('idle', 'Nobody appears to be home; ventilation stopped and the window should be closed ({temperature:.1f} °C).', **values)
            return self._note('Nobody appears to be home; heating stays off.')
        if occupancy != 'occupied':
            return self._note('Occupancy is unknown; no new thermostat mode is started.') if self.mode == 'idle' else []
        if self.mode == 'heating':
            if temperature >= low + band:
                return self._set('idle', 'Temperature reached {temperature:.1f} °C; heating stopped.', **values)
            return []
        if self.mode == 'cooling':
            if temperature <= high - band:
                return self._set('idle', 'Temperature fell to {temperature:.1f} °C; ventilation stopped and the window can be closed.', **values)
            return []
        if temperature < low:
            return self._set('heating', 'Someone is home and it is cold ({temperature:.1f} °C, below {low:g} °C); heating requested.', **values)
        if temperature > high:
            return self._set('cooling', 'Someone is home and it is warm ({temperature:.1f} °C, above {high:g} °C); ventilation or window opening requested.', **values)
        return self._note('Temperature {temperature:.1f} °C is within the comfort range.', **values)


class LightsPolicy:
    """Motion turns logical lights on; inactivity or a gesture turns them off.

    After a manual/gesture switch-off, motion cannot switch the lights back on
    until the PIR has reported no motion once, so a person still moving in the
    room is not overridden.
    """

    def __init__(self):
        self.state = 'off'
        self.manual_hold = False

    def evaluate(self, motion, last_motion_age, alarm_state, settings):
        if not settings['lights_enabled']:
            return []
        if motion['fresh'] and motion['present'] is False:
            self.manual_hold = False
        if (self.state != 'on' and not self.manual_hold and alarm_state == 'disarmed'
                and motion['fresh'] and motion['present'] is True):
            self.state = 'on'
            return [ActionIntent('lights_on', 'Motion detected; lights switched on.')]
        if (self.state == 'on' and last_motion_age is not None
                and last_motion_age >= settings['lights_off_minutes'] * 60
                and motion['present'] is not True):
            self.state = 'off'
            return [ActionIntent('lights_off', 'No motion for {minutes} min; lights switched off.',
                                 {'minutes': settings['lights_off_minutes']})]
        return []

    def switch(self, on, reason):
        self.manual_hold = not on
        if self.state == ('on' if on else 'off'):
            return []
        self.state = 'on' if on else 'off'
        return [ActionIntent('lights_on' if on else 'lights_off', reason)]
