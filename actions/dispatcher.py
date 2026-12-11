"""Record policy intents without claiming unconfigured hardware or delivery.

An optional actuator (HomeEngine with configured outputs) may turn an intent
into commands for configured doors/lights. Its answer only says whether commands
were queued; confirmation arrives later from the Arduino (see actions/outputs.py).
"""
from collections import deque
from core.contracts import ActionIntent

PHYSICAL = ('door_unlock', 'gas_cutoff', 'ventilation')
# Comfort automations keep a logical state unless a light output is configured.
LOGICAL = ('heating_on', 'heating_off', 'cooling_on', 'cooling_off', 'lights_on', 'lights_off')
PHYSICAL_PREFIX = 'No physical mapping or confirmed safe state is configured.'
LOGICAL_PREFIX = 'Logical state only; no physical output is configured.'
QUEUED_PREFIX = 'Command queued for configured outputs; the Arduino confirms each one.'


class ActionDispatcher:
    def __init__(self, actuator=None):
        self._records = deque(maxlen=32)
        self._sequence = 0
        self.actuator = actuator

    def dispatch(self, intents):
        for intent in intents:
            self._sequence += 1
            physical = intent.kind in PHYSICAL
            outputs = self.actuator(intent) if self.actuator is not None else []
            queued = [name for name, ok in outputs if ok]
            if queued:
                status, prefix = 'queued', QUEUED_PREFIX + ' '
            else:
                status = 'blocked' if physical else 'denied' if intent.kind == 'access_denied' else 'recorded'
                prefix = PHYSICAL_PREFIX + ' ' if physical else LOGICAL_PREFIX + ' ' if intent.kind in LOGICAL else ''
            self._records.append({'sequence': self._sequence, 'kind': intent.kind, 'status': status,
                                  'reason': prefix + intent.reason, 'message': intent.reason,
                                  'values': dict(intent.values or {}), 'outputs': queued})

    def snapshot(self):
        return [dict(record, values=dict(record['values']), outputs=list(record['outputs']))
                for record in self._records]
