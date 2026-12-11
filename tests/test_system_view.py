import unittest
from core.state import StateStore
from Interfata.app import create_app
from Interfata.system import system_view


class SystemReadinessTests(unittest.TestCase):
    def test_gateway_connectivity_does_not_imply_sensor_readiness(self):
        state = StateStore(source='iot')
        self.assertEqual(system_view(state.snapshot())['stage'], 'offline')
        state.set_transport(available=True, broker_connected=False, condition='broker_offline')
        self.assertIn('broker', system_view(state.snapshot())['title'])
        state.set_connected(True)
        state.set_transport(available=True, broker_connected=True, condition='diagnostic')
        self.assertEqual(system_view(state.snapshot())['stage'], 'firmware')
        state.set_transport(available=True, broker_connected=True, condition='waiting')
        self.assertEqual(system_view(state.snapshot())['stage'], 'waiting')
        state.on_sensor_event({'type': 'gas', 'ts': 2, 'raw': 100})
        state.set_transport(available=True, broker_connected=True, condition='receiving')
        self.assertEqual(system_view(state.snapshot())['stage'], 'receiving')
        state.set_transport(available=True, broker_connected=True, condition='incompatible')
        self.assertEqual(system_view(state.snapshot())['stage'], 'degraded')
        state.set_transport(available=True, broker_connected=True, condition='receiving')
        state.on_sensor_event({'type': 'dht', 'ts': 2, 'error': 1})
        self.assertEqual(system_view(state.snapshot())['stage'], 'degraded')

    def test_stale_measurements_and_disabled_source_have_distinct_actions(self):
        clock = [0]
        state = StateStore(source='iot', clock=lambda: clock[0])
        state.set_connected(True)
        state.set_transport(available=True, broker_connected=True, condition='receiving')
        state.on_sensor_event({'type': 'gas', 'ts': 2, 'raw': 100})
        clock[0] = 10
        self.assertEqual(system_view(state.snapshot())['stage'], 'stale')
        self.assertEqual(system_view(StateStore().snapshot())['stage'], 'setup')
        self.assertEqual(system_view(StateStore(demo=True).snapshot())['stage'], 'demo')

    def test_all_unconfigured_workspaces_keep_navigation_and_explicit_view(self):
        client = create_app(protect=False).test_client()
        for path in ('/', '/system', '/manage', '/manage/sensors', '/manage/cards'):
            with self.subTest(path=path):
                basic = client.get(path + '?view=basic')
                self.assertIn('basic.css', basic.text)
                self.assertNotIn('<script', basic.text)
                self.assertIn('/manage/cards?view=basic', basic.text)
                self.assertIn('/system?view=basic', basic.text)
                modern = client.get(path + '?view=modern')
                self.assertIn('dashboard.css', modern.text)
                self.assertIn('Navigare principală', modern.text)
                self.assertIn(path + '?view=basic', modern.text)


if __name__ == '__main__':
    unittest.main()
