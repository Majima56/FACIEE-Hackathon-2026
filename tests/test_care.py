"""Care alerts, door/light outputs and their home-engine wiring, with fake time and devices."""
from datetime import datetime
from types import SimpleNamespace
import unittest

from actions.outputs import OutputController, output_settings
from ai.behaviour import BehaviourAnalyzer, CareSignals, PersonState, posture
from core.home import HomeEngine
from core.state import StateStore
from policies.care import CarePolicy, care_settings

MODULE = 'mega-1'


def output(name, kind='door', pin=22, **flags):
    return dict({'name': name, 'kind': kind, 'module': MODULE, 'pin': pin, 'enabled': True}, **flags)


def person(posture_name, motion=0.0, arms=None):
    return PersonState(posture_name, motion, (.5, .5), (.3, .2, .7, .9), arms)


def landmarks(points):
    """33 pose landmarks; unspecified ones are invisible."""
    result = [SimpleNamespace(x=0.0, y=0.0, visibility=0.0) for _ in range(33)]
    for index, (x, y) in points.items():
        result[index] = SimpleNamespace(x=x, y=y, visibility=.9)
    return result


STANDING = {11: (.45, .30), 12: (.55, .30), 23: (.46, .55), 24: (.54, .55),
            25: (.46, .70), 26: (.54, .70), 27: (.46, .85), 28: (.54, .85), 0: (.5, .2)}
LYING = {11: (.30, .60), 12: (.30, .66), 23: (.60, .61), 24: (.60, .67), 0: (.2, .62)}


class OutputSettingsTests(unittest.TestCase):
    def test_exterior_door_cannot_open_on_card_or_motion(self):
        for flag in ('card', 'motion'):
            with self.assertRaisesRegex(ValueError, 'interior'):
                output_settings({'modules': [MODULE], 'outputs': [output('Front door', **{flag: True})]})
        value = output_settings({'modules': [MODULE], 'outputs': [output('Hall', interior=True, card=True, motion=True)]})
        self.assertTrue(value['outputs'][0]['card'])

    def test_pins_are_limited_to_the_firmware_list_and_unique_per_module(self):
        with self.assertRaisesRegex(ValueError, 'firmware'):
            output_settings({'modules': [MODULE], 'outputs': [output('Door', pin=13)]})
        with self.assertRaisesRegex(ValueError, 'one output'):
            output_settings({'modules': [MODULE], 'outputs': [output('A'), output('B', kind='light')]})
        with self.assertRaisesRegex(ValueError, 'module first'):
            output_settings({'modules': [], 'outputs': [output('A')]})

    def test_defaults_switch_nothing(self):
        value = output_settings()
        self.assertEqual((value['modules'], value['outputs']), ([], []))
        self.assertFalse(value['light_alert']['enabled'])


class OutputControllerTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.controller = OutputController({'modules': [MODULE], 'outputs': [
            output('Hall door', interior=True, console=True, card=True, open_ms=2000),
            output('Hall light', kind='light', pin=23, automatic=True, alert=True)],
            'light_alert': {'enabled': True, 'events': ['intrusion_alert'], 'seconds': 10}}, clock=lambda: self.now)
        self.door = self.controller.select('door')[0]

    def test_commands_wait_for_connection_and_firmware_pins(self):
        self.assertFalse(self.controller.request(self.door, 'open')[0])
        self.controller.attach(MODULE)
        self.assertFalse(self.controller.request(self.door, 'open')[0])
        self.controller.consume({'type': 'info', 'outputs': '4,22,23'}, MODULE)
        self.assertEqual(self.controller.request(self.door, 'open'), (True, 'queued'))
        command, identifier = self.controller.next_command(MODULE)
        self.assertEqual(command, 'PULSE 22 2000 0 1')
        self.assertIsNone(self.controller.next_command('other'))
        self.controller.delivery(identifier, {'ok': True})
        self.controller.consume({'type': 'output', 'pin': 22, 'id': identifier}, MODULE)
        self.assertEqual(self.controller.snapshot()['status'][self.door['id']]['state'], 'confirmed')

    def test_unconfirmed_commands_expire_and_are_never_retried(self):
        self.controller.attach(MODULE)
        self.controller.consume({'type': 'info', 'outputs': '22'}, MODULE)
        self.controller.request(self.door, 'open')
        self.controller.next_command(MODULE)
        self.now = 30
        self.controller.tick()
        self.assertEqual(self.controller.snapshot()['status'][self.door['id']]['state'], 'timed_out')
        self.assertIsNone(self.controller.next_command(MODULE))

    def test_new_session_forgets_pins_and_marks_pending_unknown(self):
        self.controller.attach(MODULE)
        self.controller.consume({'type': 'info', 'outputs': '22'}, MODULE)
        self.controller.request(self.door, 'open')
        self.controller.next_command(MODULE)
        self.controller.reset(MODULE)
        self.assertEqual(self.controller.snapshot()['status'][self.door['id']]['state'], 'unknown')
        self.assertFalse(self.controller.request(self.door, 'open')[0])

    def test_alert_flashes_at_one_hertz_then_restores_automatic_light(self):
        self.controller.attach(MODULE)
        self.controller.consume({'type': 'info', 'outputs': '22,23'}, MODULE)
        self.controller.set_lights(True)
        self.controller.next_command(MODULE)
        self.assertEqual(self.controller.flash('gas_alert'), [])
        [(light, (queued, _))] = self.controller.flash('intrusion_alert')
        self.assertTrue(queued)
        self.assertEqual(self.controller.next_command(MODULE)[0], 'PULSE 23 500 500 10')
        self.now = 12
        self.controller.tick()
        self.assertEqual(self.controller.next_command(MODULE)[0], 'OUT 23 1')


class CarePolicyTests(unittest.TestCase):
    def setUp(self):
        self.policy = CarePolicy()
        self.settings = care_settings({key: True for key in ('catatonia_enabled', 'unconscious_enabled',
                                                             'seizure_enabled', 'stroke_enabled',
                                                             'bathroom_enabled', 'late_wake_enabled')})
        self.day = datetime(2026, 12, 11, 14, 0)

    def run_vision(self, people, seconds, start=0, rhythm=None, face=None, wall=None, step=1):
        kinds = []
        for t in range(start, start + seconds, step):
            signals = CareSignals(t, tuple(people), face)
            kinds += [i.kind for i in self.policy.vision(signals, rhythm, t, self.settings, wall or self.day)]
        return kinds

    def test_settings_validate_ranges_and_times(self):
        with self.assertRaises(ValueError):
            care_settings({'wake_time': '25:00'})
        with self.assertRaises(ValueError):
            care_settings({'bathroom_minutes': 1})
        self.assertFalse(care_settings({}, form=True)['fall_enabled'])
        self.assertTrue(care_settings()['fall_enabled'])

    def test_standing_still_alerts_once_but_sitting_still_does_not(self):
        self.assertEqual(self.run_vision([person('sitting')], 16 * 60), [])
        kinds = self.run_vision([person('standing')], 16 * 60, start=2000, step=5)
        self.assertEqual(kinds, ['catatonia'])

    def test_lying_still_by_day_is_possible_unconsciousness_but_not_at_night(self):
        night = datetime(2026, 12, 11, 2, 0)
        self.assertEqual(self.run_vision([person('lying')], 120, wall=night), [])
        self.assertEqual(self.run_vision([person('lying')], 120, start=500), ['unconscious'])

    def test_rhythmic_motion_of_a_non_standing_person_is_possible_seizure(self):
        rhythm = {'hz': 2.5, 'ratio': .7, 'energy': 6.0}
        self.assertEqual(self.run_vision([person('standing', 1.0)], 30, rhythm=rhythm), [])
        self.assertEqual(self.run_vision([person('lying', 1.0)], 30, start=100, rhythm=rhythm), ['seizure'])
        self.assertEqual(self.run_vision([person('lying', 1.0)], 30, start=200,
                                         rhythm={'hz': 2.5, 'ratio': .2, 'energy': 6.0}), [])

    def test_face_asymmetry_is_compared_with_the_persons_own_baseline(self):
        self.assertEqual(self.run_vision([person('sitting', .5)], 120, face=.02), [])
        self.assertEqual(self.run_vision([person('sitting', .5)], 90, start=200, face=.15), ['stroke_signs'])

    def test_arm_drift_test_reports_the_sinking_arm(self):
        kinds = self.run_vision([person('standing', .5, (1.0, 1.0))], 2)
        kinds += self.run_vision([person('standing', .5, (1.0, .4))], 3, start=2)
        self.assertEqual(kinds, ['stroke_signs'])

    def test_bathroom_stay_ends_with_presence_elsewhere(self):
        self.policy.presence('pir', 0, self.settings)
        self.policy.presence('camera', 600, self.settings)
        self.assertEqual(self.policy.evaluate(3000, self.day, self.settings, 'occupied', 'disarmed', True, True), [])
        self.policy.presence('pir', 4000, self.settings)
        kinds = [i.kind for i in self.policy.evaluate(4000 + 31 * 60, self.day, self.settings, 'occupied',
                                                      'disarmed', True, True)]
        self.assertIn('bathroom_overstay', kinds)

    def test_camera_bathroom_stay_ends_when_nobody_is_seen(self):
        settings = dict(self.settings, bathroom_source='camera', catatonia_enabled=False, unconscious_enabled=False)
        self.policy.presence('camera', 0, settings)
        for t in range(0, 200, 5):
            self.policy.vision(CareSignals(t, ()), None, t, settings, self.day)
        self.assertEqual(self.policy.evaluate(40 * 60, self.day, settings, 'occupied', 'disarmed', True, True), [])

    def test_late_wake_from_camera_lying_after_grace(self):
        morning = datetime(2026, 12, 11, 9, 5)
        self.run_vision([person('lying')], 60, wall=datetime(2026, 12, 11, 7, 0))
        kinds = [i.kind for i in self.policy.evaluate(60, morning, self.settings, 'occupied', 'disarmed', True, False)]
        self.assertEqual(kinds, ['late_wake'])
        self.assertEqual(self.policy.evaluate(61, morning, self.settings, 'occupied', 'disarmed', True, False), [])

    def test_night_restlessness_alerts_once_and_rearms_after_calm(self):
        settings = dict(self.settings, agitation_enabled=True, agitation_minutes=20)
        night = datetime(2026, 12, 11, 2, 0)
        def evaluate(t, wall=night):
            return [i.kind for i in self.policy.evaluate(t, wall, settings, 'occupied', 'disarmed', False, True)]
        kinds = []
        for minute in range(30):
            self.policy.activity(minute * 60)
            kinds += evaluate(minute * 60 + 30)
        self.assertEqual(kinds, ['agitation'])
        self.assertEqual(evaluate(60 * 60), [])          # calm: re-armed
        for minute in range(60, 80):
            self.policy.activity(minute * 60)
        self.assertEqual(evaluate(80 * 60 - 1), ['agitation'])
        for minute in range(100, 130):                    # the same activity by day is ignored
            self.policy.activity(minute * 60)
        self.assertEqual(evaluate(130 * 60 - 1, self.day), [])

    def test_status_reports_missing_sensors(self):
        status = self.policy.status(self.settings, 0, camera_live=False, face_model=False, rhythm=False, pir_fresh=True)
        self.assertEqual(status['stroke'], 'unavailable')
        self.assertEqual(status['bathroom'], 'monitoring')
        self.assertEqual(status['fall'], 'unavailable')


class BehaviourTests(unittest.TestCase):
    def test_posture_from_landmarks(self):
        self.assertEqual(posture(landmarks(STANDING))[0], 'standing')
        self.assertEqual(posture(landmarks(LYING))[0], 'lying')
        self.assertEqual(posture(landmarks({0: (.5, .5)}))[0], 'unknown')

    def test_motion_is_measured_for_the_same_person(self):
        analyzer = BehaviourAnalyzer()
        analyzer.update(0, [landmarks(STANDING)])
        result = analyzer.update(1, [landmarks(STANDING)])
        self.assertEqual(len(result.people), 1)
        self.assertLess(result.people[0].motion, .05)


class HomeOutputTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.state = StateStore(source='iot', clock=lambda: self.now)
        self.state.set_connected(True)
        self.outputs = OutputController({'modules': [MODULE], 'outputs': [
            output('Front door', pin=22, console=True),
            output('Bedroom door', pin=24, interior=True, card=True),
            output('Hall light', kind='light', pin=23, alert=True)],
            'light_alert': {'enabled': True, 'events': ['emergency_help'], 'seconds': 30}}, clock=lambda: self.now)
        self.outputs.attach(MODULE)
        self.outputs.consume({'type': 'info', 'outputs': '4,22,23,24'}, MODULE)
        self.home = HomeEngine(self.state, clock=lambda: self.now, outputs=self.outputs, arm_delay=0)

    def commands(self):
        result = []
        while (item := self.outputs.next_command(MODULE)) is not None:
            result.append(item[0])
        return result

    def test_console_opens_console_doors_and_card_only_interior_card_doors(self):
        self.home.request('door', role='resident', verified=True)
        self.home.tick()
        self.assertEqual(self.commands(), ['PULSE 22 3000 0 1'])
        self.assertEqual(self.home.snapshot()['actions'][-1]['status'], 'queued')
        self.now = 20
        self.home.card_scanned()
        self.home.tick()
        self.assertEqual(self.commands(), ['PULSE 24 3000 0 1'])
        self.assertTrue(self.home.snapshot()['physical_outputs_configured'])

    def test_emergency_flashes_alert_lights(self):
        self.home.request('emergency', role='resident', verified=True)
        self.assertEqual(self.commands(), ['PULSE 23 500 500 30'])

    def test_care_toggle_gates_fall_alert(self):
        self.home.configure_care(care_settings({'fall_enabled': False}))
        self.assertEqual(self.home.care_needs(), {'face': False, 'rhythm': False})
        self.home.configure_care(care_settings({'stroke_enabled': True, 'seizure_enabled': True}))
        self.assertEqual(self.home.care_needs(), {'face': True, 'rhythm': True})


if __name__ == '__main__':
    unittest.main()
