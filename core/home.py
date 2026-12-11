"""Join observations, pure policies and action outcomes on the acquisition worker.

Vision results arrive from the camera thread through ``consume_vision``; both
paths share one lock. New action records are written to history and, when a
notifier is configured, handed to it without waiting for network delivery.
"""
from collections import deque
from datetime import datetime
from threading import RLock
import logging
import math
import sqlite3
import time

from actions.dispatcher import ActionDispatcher
from core.contracts import ActionIntent
from core.notifications import EVENT_IMPORTANCE
from policies.automation import LightsPolicy, ThermostatPolicy, automation_settings
from policies.care import CarePolicy, care_settings
from policies.gas import GasAlertPolicy
from policies.security import SecurityPolicy
from sensors.derived import DerivedSensors
from sensors.gestures import GestureSensor

REQUESTS = ('arm', 'disarm', 'door', 'reset_gas', 'retry_save',
            'emergency', 'acknowledge', 'lights_on', 'lights_off')
EMERGENCY_DISPLAY = 30 * 60   # seconds an unacknowledged emergency stays highlighted
DOOR_COOLDOWN = 10            # seconds between automatic (card/motion) door openings
# Which door flag a trigger needs. Card and motion never open an exterior door.
DOOR_TRIGGERS = {'console': {'console': True}, 'caretaker': {'console': True},
                 'card': {'card': True, 'interior': True}, 'motion': {'motion': True, 'interior': True}}


class HomeEngine:
    def __init__(self, state, *, gas_high=400, gas_low=300, consecutive=3,
                 cooldown=15, manual_reset=True, arm_delay=30, clock=time.monotonic,
                 saved_state=None, persist=None, automation=None, notifier=None,
                 outputs=None, care=None, wall=datetime.now):
        self.state, self.clock, self.wall = state, clock, wall
        self._lock = RLock()
        self.outputs = outputs
        self.care = CarePolicy()
        self.care_settings = care_settings(care)
        self.vision_capabilities = {'face': False, 'rhythm': False}
        self._card_scans = deque(maxlen=4)   # appended by Management without taking our lock
        self._door_at = None
        self._motion_before = None
        self.derived = DerivedSensors(gas_high=gas_high, gas_low=gas_low, consecutive=consecutive)
        self.gas = GasAlertPolicy(cooldown=cooldown, manual_reset=manual_reset)
        self.security = SecurityPolicy(arm_delay=arm_delay)
        self.actions = ActionDispatcher(actuator=self._actuate)
        self.parameters = {'gas_high': gas_high, 'gas_low': gas_low, 'gas_consecutive': consecutive,
                           'gas_cooldown': cooldown, 'gas_manual_reset': manual_reset, 'arm_delay': arm_delay}
        self.settings = automation_settings(automation)
        self.thermostat = ThermostatPolicy()
        self.lights = LightsPolicy()
        self.gestures = GestureSensor(emergency=self.settings['emergency_gesture'],
                                      lights_off=self.settings['lights_off_gesture'])
        self.notifier = notifier
        self._last_presence = None
        self._observed_since = None
        self._last_motion = None
        self._occupancy = ('unknown', 'Waiting for motion or camera input.')
        self._fall = None
        self._emergency = None
        saved_state = saved_state or {'security': 'disarmed', 'gas_latched': False}
        self.security.state = 'armed' if saved_state['security'] == 'arming' else saved_state['security']
        if saved_state['gas_latched']:
            self.gas.state = 'alert'
        self._persist = persist
        self._saved_state = dict(saved_state)
        self._storage_error = False
        self._failed_save = None
        self._requests = deque(maxlen=8)
        self._last_request = None
        self._publish()
        self._history_state = (self.security.state, self.gas.state)
        self._history_sequence = 0

    def configure(self, settings):
        """Apply caretaker automation settings (already persisted by Management)."""
        settings = automation_settings(settings)
        with self._lock:
            if (settings['emergency_gesture'], settings['lights_off_gesture']) != (
                    self.settings['emergency_gesture'], self.settings['lights_off_gesture']):
                self.gestures.configure(emergency=settings['emergency_gesture'],
                                        lights_off=settings['lights_off_gesture'])
            self.settings = settings
            # Policies re-evaluate on the acquisition worker's next tick, not on HTTP threads.
            self._publish()

    def configure_care(self, settings):
        with self._lock:
            self.care_settings = care_settings(settings)

    def care_needs(self):
        """Optional camera work the vision worker should do (read without the lock)."""
        settings = self.care_settings
        return {'face': settings['stroke_enabled'], 'rhythm': settings['seizure_enabled']}

    def card_scanned(self):
        """A registered card was scanned (called by Management; processed on tick)."""
        self._card_scans.append(self.clock())

    def _actuate(self, intent):
        """Commands for configured outputs; returns [(output name, queued)]."""
        if self.outputs is None:
            return []
        results = []
        if intent.kind == 'door_unlock':
            flags = DOOR_TRIGGERS.get((intent.values or {}).get('trigger'))
            if flags:
                results += [(door, self.outputs.request(door, 'open')) for door in self.outputs.select('door', **flags)]
        elif intent.kind in ('lights_on', 'lights_off'):
            results += self.outputs.set_lights(intent.kind == 'lights_on')
        results += self.outputs.flash(intent.kind)
        return [(output['name'], queued) for output, (queued, _) in results]

    def _automatic_door(self, trigger, now, reason):
        if self._door_at is not None and now - self._door_at < DOOR_COOLDOWN:
            return []
        if self.outputs is None or not self.outputs.select('door', **DOOR_TRIGGERS[trigger]):
            return []
        self._door_at = now
        return [ActionIntent('door_unlock', reason, {'trigger': trigger})]

    def _observations(self):
        limits = self.state.snapshot()['freshness_limits']
        return self.derived.snapshot(now=self.clock(), gas_ttl=limits['gas_raw'], motion_ttl=limits['link'])

    def reset_inputs(self):
        # A board/link reset is not proof that gas cleared or an armed home is safe.
        with self._lock:
            self.derived.reset()
            self.gas.invalidate_inputs()
            self._observed_since = None
            self._publish()

    def consume(self, event, age):
        with self._lock:
            if type(age) not in (int, float) or not math.isfinite(age) or age < 0:
                return
            now = self.clock()
            ttl = self.state.snapshot()['freshness_limits']['gas_raw']
            try:
                self.derived.consume(event, received_at=now - age, now=now, gas_ttl=ttl)
            except ValueError:
                # Validated transport metadata (INFO/error) is not a sensor observation.
                pass
            self.tick()

    def consume_vision(self, result):
        """Camera-thread entry: gestures, people presence and possible-fall onset."""
        with self._lock:
            now = self.clock()
            intents = []
            if result.people_count:
                self._last_presence = now
                self.care.presence('camera', now, self.care_settings)
            if result.possible_fall is True and self._fall is not True:
                self.care.fall(now)
                if self.care_settings['fall_enabled']:
                    intents.append(ActionIntent('possible_fall', 'The camera reported a possible fall. Verify in person; this is an experimental indication.'))
            if result.possible_fall is not None:
                self._fall = result.possible_fall
            if self.settings['gestures_enabled']:
                for event in self.gestures.consume(result.hand_signals, now):
                    if event == 'emergency':
                        intents += self._raise_emergency('gesture', now)
                    elif event == 'lights_off':
                        intents += self.lights.switch(False, 'Lights switched off by hand gesture.')
            if intents:
                self.actions.dispatch(intents)
                self._emit()
                self._publish()

    def consume_care(self, signals, rhythm=None):
        """Camera-thread entry for posture/motion/face features (ai/behaviour.py)."""
        with self._lock:
            intents = self.care.vision(signals, rhythm, self.clock(), self.care_settings, self.wall())
            if intents:
                self.actions.dispatch(intents)
                self._emit()

    def _raise_emergency(self, source, now):
        self._emergency = {'source': source, 'at': now}
        reasons = {'gesture': 'The camera recognised the emergency hand signal. Check on the resident immediately.',
                   'resident': 'Emergency help was requested from the resident console.',
                   'administrator': 'Emergency help was requested by a caretaker.'}
        return [ActionIntent('emergency_help', reasons[source], {'source': source})]

    def request(self, operation, *, role, verified):
        with self._lock:
            SecurityPolicy.authorize(role, verified)
            if operation not in REQUESTS:
                raise ValueError('Unknown household request')
            if operation in ('reset_gas', 'retry_save') and role != 'administrator':
                raise ValueError('Only a caretaker may reset the experimental gas alert')
            if operation == 'emergency':
                # Never queue behind other requests or depend on a sensor source.
                self.actions.dispatch(self._raise_emergency(role, self.clock()))
                self._emit()
                self._publish()
                self._last_request = 'Emergency alert recorded.'
                return
            if len(self._requests) == self._requests.maxlen:
                raise ValueError('Household request queue is full')
            self._requests.append((operation, role))
            self._last_request = 'Request queued for the home policy engine.'

    def _local_request(self, operation, role, observations, now):
        if operation == 'retry_save':
            self._failed_save = None
            return []
        if operation == 'reset_gas':
            return self.gas.reset(observations['gas'], role=role, verified=True)
        if operation == 'acknowledge':
            if self._emergency is None:
                raise ValueError('There is no emergency alert to acknowledge')
            self._emergency = None
            return [ActionIntent('emergency_acknowledged', 'The emergency alert was acknowledged.')]
        if operation in ('lights_on', 'lights_off'):
            on = operation == 'lights_on'
            return self.lights.switch(on, 'Lights switched on from the console.' if on else
                                      'Lights switched off from the console.')
        return self.security.request(operation, role=role, verified=True, now=now)

    def _presence(self, observations, now):
        motion = observations['motion']
        if motion['fresh']:
            if self._observed_since is None:
                self._observed_since = now
            if motion['present']:
                self._last_motion = self._last_presence = now
            if motion['recent_card_scan']:
                self._last_presence = now
        else:
            self._observed_since = None
        window = self.settings['occupancy_minutes'] * 60
        if self.security.state in ('arming', 'armed', 'alarm'):
            return 'empty', 'The logical alarm is armed, so residents are treated as away.'
        if self.settings['away_requires_alarm']:
            return 'occupied', 'Residents are treated as home until the logical alarm is armed.'
        if self._last_presence is not None and now - self._last_presence < window:
            return 'occupied', 'Recent motion, card activity or a person seen by the camera.'
        if self._observed_since is not None and now - self._observed_since >= window:
            return 'empty', 'No motion, card activity or person seen within the occupancy window.'
        return 'unknown', 'Not enough recent motion or camera input to decide.'

    def _temperature(self):
        reading = self.state.snapshot()['sensors']['temperature']
        if reading['status'] != 'current' or reading['value'] is None:
            return None
        return reading['corrected_value']

    def tick(self):
        with self._lock:
            now = self.clock()
            observations = self._observations()
            while self._requests:
                operation, role = self._requests.popleft()
                try:
                    result = self._local_request(operation, role, observations, now)
                except ValueError as exc:
                    self._last_request = str(exc)
                else:
                    self.actions.dispatch(result)
                    self._last_request = 'Policy processed the request. Inspect its action outcome; physical outputs are not configured.'
            motion = observations['motion']
            if motion['fresh'] and motion['present'] is True:
                self.care.activity(now)
            rising = motion['fresh'] and motion['present'] is True and self._motion_before is not True
            self._motion_before = motion['present'] if motion['fresh'] else None
            if rising:
                self.care.presence('pir', now, self.care_settings)
                if self.security.state == 'disarmed':
                    self.actions.dispatch(self._automatic_door('motion', now, 'Motion near an interior door marked for automatic opening.'))
            while self._card_scans:
                self._card_scans.popleft()
                self.care.presence('card', now, self.care_settings)
                self.actions.dispatch(self._automatic_door('card', now, 'A registered card was scanned; opening interior doors marked for card opening.'))
            self.actions.dispatch(self.gas.evaluate(observations['gas'], now))
            self.actions.dispatch(self.security.evaluate(observations['motion'], now))
            self._occupancy = self._presence(observations, now)
            last_motion_age = None if self._last_motion is None else now - self._last_motion
            self.actions.dispatch(self.lights.evaluate(observations['motion'], last_motion_age,
                                                       self.security.state, self.settings))
            self.actions.dispatch(self.thermostat.evaluate(self._temperature(), self._occupancy[0],
                                                           self.settings, now))
            self.actions.dispatch(self.care.evaluate(now, self.wall(), self.care_settings, self._occupancy[0],
                                                     self.security.state, self._camera_live(), motion['fresh']))
            if self.outputs is not None:
                self.outputs.tick()
            durable = {'security': self.security.state, 'gas_latched': self.gas.state in ('alert', 'cooldown')}
            if self._persist and durable != self._saved_state and durable != self._failed_save:
                try:
                    self._persist(durable)
                except (OSError, sqlite3.Error):
                    self._storage_error = True
                    self._failed_save = durable
                else:
                    self._storage_error = False
                    self._failed_save = None
                    self._saved_state = durable
            self._publish(observations)
            current = (self.security.state, self.gas.state)
            for key, before, after in zip(("alarm", "gas"), self._history_state, current):
                if before != after:
                    self.state.notify_history(kind="policy", key=key, value=after)
            self._history_state = current
            self._emit()

    def _emit(self):
        """History and notifications for each action record, exactly once."""
        for record in self.actions.snapshot():
            if record["sequence"] <= self._history_sequence:
                continue
            self._history_sequence = record["sequence"]
            try:
                detail = record["reason"].format(**record["values"])
            except (KeyError, IndexError, ValueError):
                detail = record["reason"]
            self.state.notify_history(kind="action", key=record["kind"], value=record["status"], detail=detail)
            if self.notifier is not None and record["kind"] in EVENT_IMPORTANCE:
                data = {key: value for key, value in record["values"].items()
                        if type(value) in (int, float, str, bool)}
                if record["kind"].startswith(('heating', 'cooling')):
                    data['occupancy'] = self._occupancy[0]
                try:
                    self.notifier.notify(record["kind"], record["message"], values=record["values"], data=data)
                except Exception:
                    logging.exception('Notification could not be queued')

    def _camera_live(self):
        return self.state.snapshot()['vision']['status'] == 'current'

    def care_status(self):
        with self._lock:
            observations = self._observations()
            return self.care.status(self.care_settings, self.clock(), camera_live=self._camera_live(),
                                    face_model=self.vision_capabilities['face'],
                                    rhythm=self.vision_capabilities['rhythm'],
                                    pir_fresh=observations['motion']['fresh'])

    def _public_emergency(self):
        if self._emergency is None:
            return {'active': False, 'source': None, 'age_seconds': None}
        age = max(0, self.clock() - self._emergency['at'])
        return {'active': age <= EMERGENCY_DISPLAY, 'source': self._emergency['source'],
                'age_seconds': round(age, 1)}

    def _publish(self, observations=None):
        observations = observations if observations is not None else self._observations()
        gas = observations['gas']
        public = {'gas': {**gas, 'state': self.gas.state if gas['fresh'] and gas['high_pattern'] is not None else 'unknown',
                          'latched': self.gas.state in ('alert', 'cooldown'), 'experimental': True},
                  'motion_context': observations['motion'],
                  'alarm': {'state': self.security.state, 'input_known': observations['motion']['fresh']},
                  'occupancy': {'state': self._occupancy[0], 'reason': self._occupancy[1],
                                'window_minutes': self.settings['occupancy_minutes']},
                  'thermostat': {'mode': self.thermostat.mode, 'enabled': self.settings['thermostat_enabled'],
                                 'reason': self.thermostat.reason, 'values': dict(self.thermostat.values),
                                 'heat_below': self.settings['heat_below'], 'cool_above': self.settings['cool_above']},
                  'lights': {'state': self.lights.state, 'enabled': self.settings['lights_enabled'],
                             'manual_hold': self.lights.manual_hold},
                  'emergency': self._public_emergency()}
        self.state.publish_software(public)

    def snapshot(self):
        with self._lock:
            observations = self._observations()
            return {'observations': observations, 'gas_state': self.gas.state,
                    'alarm_state': self.security.state, 'alarm_input_known': observations['motion']['fresh'],
                    'arming_seconds': None if self.security.deadline is None else max(0, round(self.security.deadline - self.clock(), 1)),
                    'actions': self.actions.snapshot(), 'last_request': self._last_request,
                    'storage_error': self._storage_error,
                    'parameters': dict(self.parameters), 'settings': dict(self.settings),
                    'occupancy': {'state': self._occupancy[0], 'reason': self._occupancy[1]},
                    'thermostat': {'mode': self.thermostat.mode, 'reason': self.thermostat.reason,
                                   'values': dict(self.thermostat.values)},
                    'lights': {'state': self.lights.state, 'manual_hold': self.lights.manual_hold},
                    'emergency': self._public_emergency(),
                    'care': {'settings': dict(self.care_settings), 'status': self.care_status()},
                    'outputs': self.outputs.snapshot() if self.outputs is not None else None,
                    'physical_outputs_configured': bool(self.outputs is not None and any(
                        o['enabled'] for o in self.outputs.snapshot()['settings']['outputs']))}
