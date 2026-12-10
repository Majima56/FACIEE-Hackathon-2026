"""Record policy intents without claiming unconfigured hardware or delivery."""
from collections import deque
from core.contracts import ActionIntent


class ActionDispatcher:
    def __init__(self):
        self._records = deque(maxlen=32)
        self._sequence = 0

    def dispatch(self, intents):
        for intent in intents:
            self._sequence += 1
            physical = intent.kind in ('door_unlock', 'gas_cutoff', 'ventilation')
            self._records.append({'sequence': self._sequence, 'kind': intent.kind,
                                  'status': 'blocked' if physical else 'denied' if intent.kind == 'access_denied' else 'recorded',
                                  'reason': ('No physical mapping or confirmed safe state is configured. ' if physical else '') + intent.reason})

    def snapshot(self):
        return [dict(record) for record in self._records]
