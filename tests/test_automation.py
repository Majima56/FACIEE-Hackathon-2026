"""Thermostat, motion lights, gestures and their notifications; no hardware or network."""
import unittest

from core.home import HomeEngine
from core.state import StateStore
from core.vision import HandSignal, VisionResult
from policies.automation import AUTOMATION_DEFAULTS, LightsPolicy, ThermostatPolicy, automation_settings
from sensors.gestures import GestureSensor


def hands(*labels, confidence=.9):
    return tuple(HandSignal(label, confidence) for label in labels)


class RecordingNotifier:
    def __init__(self):
        self.sent = []

    def notify(self, kind, message, *, importance=None, values=None, data=None):
        self.sent.append({'kind': kind, 'message': message, 'values': values, 'data': data})
        return True


class GestureTests(unittest.TestCase):
    def test_signal_for_help_needs_open_palm_then_held_fist(self):
        sensor = GestureSensor()
        self.assertEqual(sensor.consume(hands('Closed Fist'), 0), ())
        self.assertEqual(sensor.consume(hands('Closed Fist'), .3), ())
        self.assertEqual(sensor.consume(hands('Closed Fist'), .6), ())  # no palm first
        self.assertEqual(sensor.consume(hands('Open Palm'), 1), ())
        self.assertEqual(sensor.consume(hands('Closed Fist'), 1.3), ())
        self.assertEqual(sensor.consume(hands('Closed Fist'), 1.6), ('emergency',))
        self.assertEqual(sensor.consume(hands('Closed Fist'), 1.9), ())  # held: fires once
        # Repeated within the cooldown is ignored, later it fires again.
        for at, label in ((3, 'Open Palm'), (3.3, 'Closed Fist'), (3.6, 'Closed Fist')):
            self.assertEqual(sensor.consume(hands(label), at), ())
        for at, label in ((70, 'Open Palm'), (70.3, 'Closed Fist')):
            sensor.consume(hands(label), at)
        self.assertEqual(sensor.consume(hands('Closed Fist'), 70.6), ('emergency',))

    def test_help_signal_expires_and_low_confidence_is_ignored(self):
        sensor = GestureSensor()
        sensor.consume(hands('Open Palm'), 0)
        sensor.consume(hands('Closed Fist'), 4.5)
        self.assertEqual(sensor.consume(hands('Closed Fist'), 5), ())
        sensor.consume(hands('Open Palm'), 10)
        sensor.consume(hands('Closed Fist', confidence=.3), 10.3)
        self.assertEqual(sensor.consume(hands('Closed Fist', confidence=.3), 10.6), ())

    def test_lights_off_gesture_fires_once_per_hold_and_gap_breaks_hold(self):
        sensor = GestureSensor()
        self.assertEqual(sensor.consume(hands('Thumb Down'), 0), ())
        self.assertEqual(sensor.consume(hands('Thumb Down'), .3), ('lights_off',))
        self.assertEqual(sensor.consume(hands('Thumb Down'), .6), ())
        sensor.consume((), 1)
        sensor.consume(hands('Thumb Down'), 10)
        self.assertEqual(sensor.consume(hands('Thumb Down'), 12), ())  # 2 s gap is not a hold
        self.assertEqual(sensor.consume(hands('Thumb_Down'), 12.3), ('lights_off',))

    def test_single_gesture_emergency_and_conflicts(self):
        sensor = GestureSensor(emergency='Victory', lights_off='Thumb Down')
        for at in (0, .3):
            self.assertEqual(sensor.consume(hands('Victory'), at), ())
        self.assertEqual(sensor.consume(hands('Victory'), .6), ('emergency',))
        with self.assertRaises(ValueError):
            GestureSensor(emergency='signal_for_help', lights_off='Closed Fist')
        with self.assertRaises(ValueError):
            GestureSensor(emergency='Wave')


class PolicyTests(unittest.TestCase):
    def settings(self, **changes):
        return dict(AUTOMATION_DEFAULTS, **changes)

    def kinds(self, intents):
        return [intent.kind for intent in intents]

    def test_thermostat_occupied_heat_cool_hysteresis_and_empty(self):
        policy, settings = ThermostatPolicy(), self.settings()
        self.assertEqual(self.kinds(policy.evaluate(18, 'occupied', settings, 0)), ['heating_on'])
        self.assertEqual(policy.evaluate(20.2, 'occupied', settings, 1), [])  # inside the band
        self.assertEqual(self.kinds(policy.evaluate(20.5, 'occupied', settings, 2)), ['heating_off'])
        self.assertEqual(self.kinds(policy.evaluate(27, 'occupied', settings, 3)), ['cooling_on'])
        self.assertEqual(self.kinds(policy.evaluate(25.5, 'occupied', settings, 4)), ['cooling_off'])
        policy.evaluate(15, 'occupied', settings, 5)
        intents = policy.evaluate(15, 'empty', settings, 6)
        self.assertEqual(self.kinds(intents), ['heating_off'])
        self.assertIn('{temperature', intents[0].reason)
        self.assertEqual(intents[0].values['temperature'], 15)
        self.assertEqual(policy.evaluate(15, 'empty', settings, 7), [])
        self.assertEqual(policy.evaluate(15, 'unknown', settings, 8), [])  # never starts when unknown
        self.assertEqual(policy.mode, 'idle')

    def test_thermostat_stops_without_temperature_after_grace_and_when_disabled(self):
        policy, settings = ThermostatPolicy(), self.settings()
        policy.evaluate(10, 'occupied', settings, 0)
        self.assertEqual(policy.evaluate(None, 'occupied', settings, 1), [])
        self.assertEqual(self.kinds(policy.evaluate(None, 'occupied', settings, 200)), ['heating_off'])
        policy.evaluate(10, 'occupied', settings, 201)
        self.assertEqual(self.kinds(policy.evaluate(10, 'occupied', self.settings(thermostat_enabled=False), 202)),
                         ['heating_off'])

    def test_lights_follow_motion_timeout_and_manual_hold(self):
        lights, settings = LightsPolicy(), self.settings(lights_off_minutes=1)
        moving = {'fresh': True, 'present': True}
        still = {'fresh': True, 'present': False}
        self.assertEqual(lights.evaluate(moving, None, 'armed', settings), [])  # not while armed
        self.assertEqual(self.kinds(lights.evaluate(moving, 0, 'disarmed', settings)), ['lights_on'])
        self.assertEqual(lights.evaluate(still, 30, 'disarmed', settings), [])
        self.assertEqual(self.kinds(lights.evaluate(still, 60, 'disarmed', settings)), ['lights_off'])
        lights.evaluate(moving, 0, 'disarmed', settings)
        self.assertEqual(self.kinds(lights.switch(False, 'gesture')), ['lights_off'])
        self.assertEqual(lights.evaluate(moving, 0, 'disarmed', settings), [])  # held off
        lights.evaluate(still, 1, 'disarmed', settings)
        self.assertEqual(self.kinds(lights.evaluate(moving, 0, 'disarmed', settings)), ['lights_on'])

    def test_settings_validation(self):
        self.assertEqual(automation_settings(), AUTOMATION_DEFAULTS)
        form = {'thermostat_enabled': 'on', 'heat_below': '19.5', 'cool_above': '27', 'hysteresis': '0.5',
                'occupancy_minutes': '20', 'lights_off_minutes': '3', 'emergency_gesture': 'signal_for_help',
                'lights_off_gesture': 'Thumb Down'}
        value = automation_settings(form, form=True)
        self.assertEqual((value['heat_below'], value['lights_enabled'], value['occupancy_minutes']), (19.5, False, 20))
        for bad in ({'heat_below': 'nan'}, {'heat_below': '25', 'cool_above': '25.5'},
                    {'occupancy_minutes': '2'}, {'lights_off_gesture': 'Open Palm'},
                    {'emergency_gesture': 'Wave'}):
            with self.assertRaises(ValueError):
                automation_settings(dict(form, **bad), form=True)


class HomeAutomationTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.state = StateStore(source='iot', clock=lambda: self.now)
        self.state.set_connected(True)
        self.notifier = RecordingNotifier()
        self.home = HomeEngine(self.state, clock=lambda: self.now, arm_delay=0, notifier=self.notifier,
                               automation={'occupancy_minutes': 5})
        self.ts = 0

    def event(self, kind, **fields):
        self.ts += 1
        event = {'type': kind, 'ts': self.ts * 1000, **fields}
        self.state.on_sensor_event(event)
        self.home.consume(event, 0)

    def sent(self):
        return [item['kind'] for item in self.notifier.sent]

    def test_occupied_and_cold_requests_heating_then_empty_home_stops_it(self):
        self.event('pir', motion=1)
        self.event('dht', temp=17.0, hum=40)
        self.assertEqual(self.home.snapshot()['thermostat']['mode'], 'heating')
        self.assertEqual(self.sent(), ['lights_on', 'heating_on'])
        heating = self.notifier.sent[1]
        self.assertEqual(heating['data'], {'temperature': 17.0, 'low': 20.0, 'high': 26.0, 'occupancy': 'occupied'})
        record = [r for r in self.home.snapshot()['actions'] if r['kind'] == 'heating_on'][0]
        self.assertEqual(record['status'], 'recorded')
        self.assertTrue(record['reason'].startswith('Logical state only'))
        # Arming the alarm means residents left: heating stops with a low-importance notice.
        self.home.request('arm', role='resident', verified=True)
        self.event('pir', motion=0)
        self.event('dht', temp=17.0, hum=40)
        self.assertEqual(self.home.snapshot()['thermostat']['mode'], 'idle')
        self.assertIn('heating_off', self.sent())

    def test_no_presence_for_the_window_means_empty(self):
        for _ in range(3):
            self.event('pir', motion=0)
            self.event('dht', temp=17.0, hum=40)
            self.assertEqual(self.home.snapshot()['occupancy']['state'], 'unknown')
            self.now += 2
        for _ in range(160):
            self.now += 2
            self.event('pir', motion=0)
        self.event('dht', temp=17.0, hum=40)
        self.assertEqual(self.home.snapshot()['occupancy']['state'], 'empty')
        self.assertEqual(self.home.snapshot()['thermostat']['mode'], 'idle')
        self.assertNotIn('heating_on', self.sent())

    def test_warm_and_occupied_requests_ventilation(self):
        self.home.consume_vision(VisionResult(source='test', hand_signals=(), people_count=1))
        self.event('pir', motion=0)
        self.event('dht', temp=29.0, hum=40)
        self.assertEqual(self.home.snapshot()['thermostat']['mode'], 'cooling')
        self.assertIn('cooling_on', self.sent())

    def test_emergency_gesture_sends_alarm_and_lights_gesture_sends_low_notice(self):
        for at, label in ((0, 'Open Palm'), (.3, 'Closed Fist'), (.6, 'Closed Fist')):
            self.now += .3
            self.home.consume_vision(VisionResult(source='test', hand_signals=hands(label)))
        self.assertEqual(self.sent(), ['emergency_help'])
        self.assertEqual(self.notifier.sent[0]['data'], {'source': 'gesture'})
        self.assertTrue(self.state.snapshot()['software_sensors']['emergency']['active'])
        self.event('pir', motion=1)
        for _ in range(2):
            self.now += .3
            self.home.consume_vision(VisionResult(source='test', hand_signals=hands('Thumb Down')))
        self.assertEqual(self.sent()[-2:], ['lights_on', 'lights_off'])
        self.home.request('acknowledge', role='resident', verified=True)
        self.home.tick()
        self.assertEqual(self.sent()[-1], 'emergency_acknowledged')
        self.assertFalse(self.home.snapshot()['emergency']['active'])

    def test_possible_fall_onset_is_notified_once(self):
        for fall in (False, True, True, False, True):
            self.home.consume_vision(VisionResult(source='test', possible_fall=fall))
        self.assertEqual(self.sent(), ['possible_fall', 'possible_fall'])

    def test_console_emergency_works_without_queue_or_sensor_source(self):
        state = StateStore(source='disabled')
        notifier = RecordingNotifier()
        home = HomeEngine(state, notifier=notifier)
        home.request('emergency', role='resident', verified=True)
        self.assertEqual([item['kind'] for item in notifier.sent], ['emergency_help'])
        with self.assertRaises(ValueError):
            home.request('emergency', role='resident', verified=False)

    def test_disabled_gestures_and_configure(self):
        self.home.configure(dict(AUTOMATION_DEFAULTS, gestures_enabled=False))
        for label in ('Open Palm', 'Closed Fist', 'Closed Fist'):
            self.now += .3
            self.home.consume_vision(VisionResult(source='test', hand_signals=hands(label)))
        self.assertEqual(self.sent(), [])
        with self.assertRaises(ValueError):
            self.home.configure(dict(AUTOMATION_DEFAULTS, heat_below=40))


if __name__ == '__main__':
    unittest.main()
