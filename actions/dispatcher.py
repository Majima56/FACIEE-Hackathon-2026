"""Record policy intents without claiming unconfigured hardware or delivery."""
from collections import deque
from core.contracts import ActionIntent

PHYSICAL = ('door_unlock', 'gas_cutoff', 'ventilation')
# Comfort automations keep a logical state; no heater, fan, window or lamp is wired.
LOGICAL = ('heating_on', 'heating_off', 'cooling_on', 'cooling_off', 'lights_on', 'lights_off')
PHYSICAL_PREFIX = 'No physical mapping or confirmed safe state is configured.'
LOGICAL_PREFIX = 'Logical state only; no physical output is configured.'


class ActionDispatcher:
    def __init__(self):
        self._records = deque(maxlen=32)
        self._sequence = 0

    def dispatch(self, intents):
        for intent in intents:
            self._sequence += 1
            physical = intent.kind in PHYSICAL
            prefix = PHYSICAL_PREFIX + ' ' if physical else LOGICAL_PREFIX + ' ' if intent.kind in LOGICAL else ''
            self._records.append({'sequence': self._sequence, 'kind': intent.kind,
                                  'status': 'blocked' if physical else 'denied' if intent.kind == 'access_denied' else 'recorded',
                                  'reason': prefix + intent.reason, 'message': intent.reason,
                                  'values': dict(intent.values or {})})

    def snapshot(self):
        return [dict(record, values=dict(record['values'])) for record in self._records]
