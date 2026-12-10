"""Experimental ADC alert policy; not calibration or certified gas protection."""
from core.contracts import ActionIntent


class GasAlertPolicy:
    def __init__(self, *, cooldown=15, manual_reset=True):
        if not 0 <= cooldown <= 600:
            raise ValueError('Gas cooldown must be between 0 and 600 seconds')
        self.cooldown, self.manual_reset = cooldown, manual_reset
        self.state = 'observing'
        self._low_since = None

    def invalidate_inputs(self):
        self._low_since = None
        if self.state == 'cooldown':
            self.state = 'alert'

    def evaluate(self, gas, now):
        if not gas['fresh'] or gas['high_pattern'] is None:
            self._low_since = None
            if self.state == 'cooldown':
                self.state = 'alert'
            return []
        if gas['high_pattern']:
            if self.state == 'observing':
                self.state = 'alert'
                return [ActionIntent('gas_alert', 'Consecutive raw ADC samples exceeded the configured experimental threshold.'),
                        ActionIntent('gas_cutoff', 'A gas cutoff was requested by policy; no wiring/function is assumed.'),
                        ActionIntent('ventilation', 'A ventilation action was requested by policy; no output is configured.')]
            self.state, self._low_since = 'alert', None
        elif self.state != 'observing' and not self.manual_reset:
            if gas['below_reset_level']:
                if self._low_since is None:
                    self._low_since, self.state = now, 'cooldown'
                elif now - self._low_since >= self.cooldown:
                    self.state, self._low_since = 'observing', None
                    return [ActionIntent('gas_alert_reset', 'Configured low-level cooldown completed; no actuator state was restored.')]
            else:
                self.state, self._low_since = 'alert', None
        return []

    def reset(self, gas, *, role, verified):
        if role != 'administrator' or not verified:
            raise ValueError('Administrator authentication is required to reset this alert')
        if not gas['fresh'] or not gas['below_reset_level']:
            raise ValueError('A fresh raw reading at or below the reset level is required')
        self.state, self._low_since = 'observing', None
        return [ActionIntent('gas_alert_reset', 'Administrator reset the software alert; no actuator state changed.')]
