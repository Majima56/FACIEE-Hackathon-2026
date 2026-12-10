import sqlite3
import unittest
from core.home import HomeEngine
from core.state import StateStore
from sensors.derived import DerivedSensors
from policies.security import SecurityPolicy


class DerivedSensorTests(unittest.TestCase):
    def test_distinct_samples_not_repeated_wireless_snapshots_form_gas_pattern(self):
        sensors = DerivedSensors()
        for timestamp in (1, 2, 3):
            sensors.consume({'type': 'gas', 'ts': timestamp, 'sample_ts': timestamp, 'raw': 450,
                             'aggregate_sample': True}, received_at=timestamp, now=timestamp, gas_ttl=5)
        for received in (4, 5):
            sensors.consume({'type': 'gas', 'ts': received, 'sample_ts': 3, 'raw': 450,
                             'aggregate_sample': True}, received_at=3, now=received, gas_ttl=5)
        result = sensors.snapshot(now=5, gas_ttl=5, motion_ttl=8)
        self.assertTrue(result['gas']['high_pattern'])
        self.assertEqual(result['gas']['high_streak'], 3)
        result = sensors.snapshot(now=9, gas_ttl=5, motion_ttl=8)
        self.assertIsNone(result['gas']['high_pattern'])
        self.assertEqual(result['gas']['high_streak'], 0)

    def test_unknown_aggregate_sample_time_cannot_fake_consecutive_readings(self):
        sensors = DerivedSensors()
        for timestamp in range(10):
            sensors.consume({'type': 'gas', 'ts': timestamp, 'raw': 900, 'aggregate_sample': True},
                            received_at=timestamp, now=timestamp, gas_ttl=5)
        self.assertIsNone(sensors.snapshot(now=9, gas_ttl=5, motion_ttl=8)['gas']['high_pattern'])

    def test_legacy_cached_read_response_is_not_a_new_physical_sample(self):
        from core.iot import payload_events
        sensors = DerivedSensors()
        for timestamp in range(5):
            event = payload_events({'type': 'gas', 'ts': timestamp, 'raw': 900, 'id': '0' * 32})[0]
            sensors.consume(event, received_at=timestamp, now=timestamp, gas_ttl=5)
        self.assertIsNone(sensors.snapshot(now=4, gas_ttl=5, motion_ttl=8)['gas']['high_pattern'])

    def test_motion_card_correlation_is_observation_not_authorization(self):
        sensors = DerivedSensors()
        sensors.consume({'type': 'rfid', 'ts': 1, 'uid': '01020304'}, received_at=1, now=1, gas_ttl=5)
        sensors.consume({'type': 'pir', 'ts': 2, 'motion': 1}, received_at=2, now=2, gas_ttl=5)
        value = sensors.snapshot(now=2, gas_ttl=5, motion_ttl=8)
        self.assertTrue(value['motion']['motion_with_card_activity'])
        policy = SecurityPolicy(arm_delay=0)
        with self.assertRaises(ValueError):
            policy.request('disarm', role='resident', verified=False, now=2)
        policy.request('arm', role='resident', verified=True, now=2)
        result = policy.evaluate(value['motion'], 2)
        self.assertEqual(policy.state, 'alarm')
        self.assertEqual([x.kind for x in result], ['alarm_armed', 'intrusion_alert'])


class HomeEngineTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.state = StateStore(source='iot', clock=lambda: self.now)
        self.state.set_connected(True)
        self.home = HomeEngine(self.state, clock=lambda: self.now, arm_delay=0)

    def gas(self, raw, sample):
        self.now = sample
        event = {'type': 'gas', 'ts': sample * 1000, 'sample_ts': sample * 1000, 'raw': raw}
        self.state.on_sensor_event(event)
        self.home.consume(event, 0)

    def test_gas_decision_latches_but_cutoff_and_ventilation_are_blocked(self):
        for sample in (1, 2, 3):
            self.gas(450, sample)
        self.assertEqual(self.home.snapshot()['gas_state'], 'alert')
        records = self.home.snapshot()['actions']
        self.assertEqual([r['status'] for r in records], ['recorded', 'blocked', 'blocked'])
        self.home.consume({'type': 'boot', 'ts': 0}, 0)
        self.assertEqual(self.home.snapshot()['gas_state'], 'alert')
        self.home.request('reset_gas', role='administrator', verified=True)
        self.home.tick()
        self.assertEqual(self.home.snapshot()['gas_state'], 'alert')
        self.assertIn('fresh', self.home.snapshot()['last_request'])
        self.gas(200, 4)
        self.home.request('reset_gas', role='administrator', verified=True)
        self.home.tick()
        self.assertEqual(self.home.snapshot()['gas_state'], 'observing')

    def test_alarm_and_alert_latch_survive_restoration_without_actuator_replay(self):
        saved = {'security': 'armed', 'gas_latched': True}
        home = HomeEngine(self.state, saved_state=saved, clock=lambda: self.now)
        self.assertEqual(home.snapshot()['alarm_state'], 'armed')
        self.assertFalse(home.snapshot()['alarm_input_known'])
        self.assertEqual(home.snapshot()['gas_state'], 'alert')
        self.assertEqual(home.snapshot()['actions'], [])
        home.reset_inputs()
        self.assertEqual(home.snapshot()['alarm_state'], 'armed')

    def test_verified_door_request_records_blocked_hardware_not_open_door(self):
        self.home.request('door', role='resident', verified=True)
        self.home.tick()
        result = self.home.snapshot()['actions'][-1]
        self.assertEqual(result['kind'], 'door_unlock')
        self.assertEqual(result['status'], 'blocked')
        self.assertFalse(self.home.snapshot()['physical_outputs_configured'])

    def test_storage_failure_is_reported_without_repeated_write_stall(self):
        calls = []
        def save(value):
            calls.append(value)
            raise sqlite3.OperationalError('unavailable')
        home = HomeEngine(self.state, persist=save, arm_delay=0, clock=lambda: self.now)
        home.request('arm', role='administrator', verified=True)
        home.tick()
        self.assertTrue(home.snapshot()['storage_error'])
        home.tick()
        self.assertEqual(len(calls), 1)
        home.request('retry_save', role='administrator', verified=True)
        home.tick()
        self.assertEqual(len(calls), 2)


if __name__ == '__main__':
    unittest.main()
