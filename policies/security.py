"""Logical intruder alarm and access decisions; never trusts a bare RFID UID."""
from core.contracts import ActionIntent


class SecurityPolicy:
    def __init__(self, *, arm_delay=30):
        if not 0 <= arm_delay <= 300:
            raise ValueError('Arming delay must be between 0 and 300 seconds')
        self.arm_delay = arm_delay
        self.state, self.deadline = 'disarmed', None
        self._input_fault = False

    @staticmethod
    def authorize(role, verified):
        if role not in ('administrator', 'resident') or not verified:
            raise ValueError('A verified caretaker or card-plus-PIN resident is required')

    def request(self, operation, *, role, verified, now):
        self.authorize(role, verified)
        if operation == 'arm':
            if self.state != 'disarmed':
                raise ValueError('The logical alarm is already arming, armed or triggered')
            self.state, self.deadline = 'arming', now + self.arm_delay
            return [ActionIntent('alarm_arming', 'Logical alarm exit delay started.')]
        if operation == 'disarm':
            self.state, self.deadline = 'disarmed', None
            return [ActionIntent('alarm_disarmed', 'Logical alarm disarmed by an authenticated request.')]
        if operation == 'door':
            return [ActionIntent('door_unlock', 'Authenticated role may request access; this is not confirmation that a door opened.',
                                 {'trigger': 'console' if role == 'resident' else 'caretaker'})]
        raise ValueError('Unknown security operation')

    def evaluate(self, motion, now):
        result = []
        if self.state == 'arming' and now >= self.deadline:
            self.state, self.deadline = 'armed', None
            result.append(ActionIntent('alarm_armed', 'Logical alarm exit delay completed.'))
        fault = self.state in ('arming', 'armed', 'alarm') and not motion['fresh']
        if fault and not self._input_fault:
            result.append(ActionIntent('security_input_fault', 'The logical alarm is active but motion input is unknown or stale.'))
        elif self._input_fault and motion['fresh']:
            result.append(ActionIntent('security_input_restored', 'Recent motion input is available again.'))
        self._input_fault = fault
        if self.state == 'armed' and motion['fresh'] and motion['present'] is True:
            self.state = 'alarm'
            result.append(ActionIntent('intrusion_alert', 'Motion was observed while the logical alarm was armed.'))
        return result
