"""Temporal software sensors. No authorization, notifications or device writes."""
from core.telemetry import readings_from_event


class DerivedSensors:
    def __init__(self, *, gas_high=400, gas_low=300, consecutive=3, card_window=10):
        if not (type(gas_high) is int and type(gas_low) is int and 0 <= gas_low < gas_high <= 1023):
            raise ValueError('Gas ADC bounds require 0 <= low < high <= 1023')
        if type(consecutive) is not int or not 1 <= consecutive <= 20:
            raise ValueError('Consecutive sample count must be between 1 and 20')
        self.high, self.low, self.required = gas_high, gas_low, consecutive
        self.card_window = card_window
        self.reset()

    def reset(self):
        self.gas = self.gas_at = self.gas_key = None
        self.high_count = 0
        self.motion = self.motion_at = self.card_at = None
        self.sample_timing_known = False

    def consume(self, event, *, received_at, now, gas_ttl):
        readings_from_event(event)
        kind = event['type']
        if kind == 'boot':
            self.reset()
        elif kind == 'gas':
            timing_known = 'sample_ts' in event or not event.get('aggregate_sample')
            key = event.get('sample_ts', event['ts']) if timing_known else None
            old_at = self.gas_at
            self.gas, self.gas_at = event['raw'], received_at
            self.sample_timing_known = timing_known
            if not timing_known or now - received_at > gas_ttl:
                self.high_count = 0
            elif key != self.gas_key:
                if old_at is None or received_at - old_at > gas_ttl:
                    self.high_count = 0
                self.high_count = self.high_count + 1 if self.gas >= self.high else 0
            self.gas_key = key
        elif kind == 'pir':
            self.motion, self.motion_at = bool(event['motion']), received_at
        elif kind == 'rfid' and not event.get('enrollment_id'):
            self.card_at = received_at

    def snapshot(self, *, now, gas_ttl, motion_ttl):
        gas_fresh = self.gas_at is not None and 0 <= now - self.gas_at <= gas_ttl
        if not gas_fresh:
            self.high_count = 0
        motion_fresh = self.motion_at is not None and 0 <= now - self.motion_at <= motion_ttl
        card_recent = self.card_at is not None and 0 <= now - self.card_at <= self.card_window
        pattern = (None if not gas_fresh or not self.sample_timing_known else
                   self.high_count >= self.required)
        return {'gas': {'raw': self.gas, 'fresh': gas_fresh,
                        'sample_timing_known': self.sample_timing_known,
                        'high_streak': self.high_count, 'high_pattern': pattern,
                        'below_reset_level': gas_fresh and self.gas <= self.low,
                        'high_threshold': self.high, 'low_threshold': self.low,
                        'required_samples': self.required},
                'motion': {'present': self.motion if motion_fresh else None, 'fresh': motion_fresh,
                           'recent_card_scan': card_recent,
                           'motion_with_card_activity': bool(self.motion and card_recent) if motion_fresh else None}}
