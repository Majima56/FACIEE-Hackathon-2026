"""Join observations, pure policies and action outcomes on the acquisition worker."""
from collections import deque
from threading import RLock
import math
import sqlite3
import time

from actions.dispatcher import ActionDispatcher
from policies.gas import GasAlertPolicy
from policies.security import SecurityPolicy
from sensors.derived import DerivedSensors


class HomeEngine:
    def __init__(self, state, *, gas_high=400, gas_low=300, consecutive=3,
                 cooldown=15, manual_reset=True, arm_delay=30, clock=time.monotonic,
                 saved_state=None, persist=None):
        self.state, self.clock = state, clock
        self._lock = RLock()
        self.derived = DerivedSensors(gas_high=gas_high, gas_low=gas_low, consecutive=consecutive)
        self.gas = GasAlertPolicy(cooldown=cooldown, manual_reset=manual_reset)
        self.security = SecurityPolicy(arm_delay=arm_delay)
        self.actions = ActionDispatcher()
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

    def _observations(self):
        limits = self.state.snapshot()['freshness_limits']
        return self.derived.snapshot(now=self.clock(), gas_ttl=limits['gas_raw'], motion_ttl=limits['link'])

    def reset_inputs(self):
        # A board/link reset is not proof that gas cleared or an armed home is safe.
        with self._lock:
            self.derived.reset()
            self.gas.invalidate_inputs()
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

    def request(self, operation, *, role, verified):
        with self._lock:
            SecurityPolicy.authorize(role, verified)
            if operation not in ('arm', 'disarm', 'door', 'reset_gas', 'retry_save'):
                raise ValueError('Unknown household request')
            if operation in ('reset_gas', 'retry_save') and role != 'administrator':
                raise ValueError('Only an administrator may reset the experimental gas alert')
            if len(self._requests) == self._requests.maxlen:
                raise ValueError('Household request queue is full')
            self._requests.append((operation, role))
            self._last_request = 'Request queued for the home policy engine.'

    def tick(self):
        with self._lock:
            now = self.clock()
            observations = self._observations()
            while self._requests:
                operation, role = self._requests.popleft()
                try:
                    if operation == 'retry_save':
                        self._failed_save = None
                        result = []
                    elif operation == 'reset_gas':
                        result = self.gas.reset(observations['gas'], role=role, verified=True)
                    else:
                        result = self.security.request(operation, role=role, verified=True, now=now)
                except ValueError as exc:
                    self._last_request = str(exc)
                else:
                    self.actions.dispatch(result)
                    self._last_request = 'Policy processed the request. Inspect its action outcome; physical outputs are not configured.'
            self.actions.dispatch(self.gas.evaluate(observations['gas'], now))
            self.actions.dispatch(self.security.evaluate(observations['motion'], now))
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
            for record in self.actions.snapshot():
                if record["sequence"] > self._history_sequence:
                    self.state.notify_history(kind="action", key=record["kind"], value=record["status"], detail=record["reason"])
                    self._history_sequence = record["sequence"]

    def _publish(self, observations=None):
        observations = observations if observations is not None else self._observations()
        gas = observations['gas']
        public = {'gas': {**gas, 'state': self.gas.state if gas['fresh'] and gas['high_pattern'] is not None else 'unknown',
                          'latched': self.gas.state in ('alert', 'cooldown'), 'experimental': True},
                  'motion_context': observations['motion']}
        self.state.publish_software(public)

    def snapshot(self):
        with self._lock:
            observations = self._observations()
            return {'observations': observations, 'gas_state': self.gas.state,
                    'alarm_state': self.security.state, 'alarm_input_known': observations['motion']['fresh'],
                    'arming_seconds': None if self.security.deadline is None else max(0, round(self.security.deadline - self.clock(), 1)),
                    'actions': self.actions.snapshot(), 'last_request': self._last_request,
                    'storage_error': self._storage_error,
                    'physical_outputs_configured': False}
