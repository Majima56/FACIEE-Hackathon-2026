import tempfile
import unittest
from pathlib import Path

from core.history import HistoryStore
from core.state import StateStore
from core.vision import VisionResult


class ObserverSpy:
    def __init__(self):
        self.calls = []

    def __call__(self, **fields):
        self.calls.append(fields)

    def text(self):
        return str(self.calls)


class HistoryStoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "history.db"

    def tearDown(self):
        self._tmp.cleanup()

    def make(self, **kwargs):
        return HistoryStore(self.path, **kwargs)

    def test_record_and_recent_roundtrip_newest_first(self):
        history = self.make()
        self.assertTrue(history.record(kind="gas", value="123"))
        self.assertTrue(history.record(kind="pir", value="motion", detail="front door"))
        rows = history.recent()
        self.assertEqual([row["kind"] for row in rows], ["pir", "gas"])
        self.assertEqual(rows[0]["detail"], "front door")
        self.assertTrue(rows[0]["id"] > rows[1]["id"])
        self.assertRegex(rows[0]["recorded_at"], r"^\d{4}-\d{2}-\d{2}T")

    def test_fields_are_bounded_and_empty_kind_is_rejected(self):
        history = self.make()
        self.assertTrue(history.record(kind="x" * 999, value="v" * 999, detail="d" * 999))
        row = history.recent()[0]
        self.assertEqual(len(row["kind"]), 32)
        self.assertEqual(len(row["value"]), 80)
        self.assertEqual(len(row["detail"]), 200)
        self.assertFalse(history.record(kind="   "))
        self.assertFalse(history.record(kind=None))

    def test_replayed_records_beyond_recovery_age_are_skipped(self):
        history = self.make()
        self.assertTrue(history.record(kind="gas", value="1", age_seconds=10))
        self.assertFalse(history.record(kind="gas", value="2", age_seconds=61))
        self.assertFalse(history.record(kind="gas", value="3", age_seconds=-1))
        self.assertFalse(history.record(kind="gas", value="4", age_seconds="x"))
        self.assertEqual([row["value"] for row in history.recent()], ["1"])

    def test_row_cap_prunes_oldest_events(self):
        history = self.make(max_rows=5, prune_interval=2)
        for index in range(12):
            history.record(kind="gas", value=str(index))
        rows = history.recent(limit=100)
        self.assertEqual(len(rows), 5)
        self.assertEqual([row["value"] for row in reversed(rows)],
                         ["7", "8", "9", "10", "11"])

    def test_recent_filters_and_validation(self):
        history = self.make()
        history.record(kind="gas", value="1")
        history.record(kind="pir", value="motion")
        self.assertEqual([row["kind"] for row in history.recent(kind="gas")], ["gas"])
        self.assertEqual(history.recent(limit=0), history.recent(limit=1))
        for kwargs in ({"limit": "x"}, {"limit": None}, {"before": 0}, {"before": "5"}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    history.recent(**kwargs)

    def test_before_returns_strictly_older_rows(self):
        history = self.make()
        for index in range(4):
            history.record(kind="gas", value=str(index))
        rows = history.recent(limit=2)
        older = history.recent(limit=10, before=rows[-1]["id"])
        self.assertEqual([row["value"] for row in older], ["1", "0"])


class StateObserverTests(unittest.TestCase):
    def setUp(self):
        self.spy = ObserverSpy()
        self.now = 0
        self.state = StateStore(clock=lambda: self.now, observers=(self.spy,))
        self.state.set_connected(True)

    def send(self, kind, **fields):
        return self.state.on_sensor_event({"type": kind, "ts": int(self.now * 1000), **fields})

    def test_admitted_sensor_events_are_summarized(self):
        self.send("dht", temp=22.5, hum=40)
        self.send("gas", raw=123)
        self.send("pir", motion=1)
        self.send("relay", on=0)
        self.send("rfid", uid="231BB5FA")
        self.send("boot")
        summaries = [(call["kind"], call["value"]) for call in self.spy.calls[1:]]
        self.assertEqual(summaries, [
            ("dht", "22.5 \u00b0C \u00b7 40 %"), ("gas", "123"),
            ("pir", "motion"), ("relay", "off"),
            ("rfid", "card scanned"), ("boot", "device reboot")])

    def test_rfid_uid_never_reaches_observers(self):
        self.send("rfid", uid="231BB5FA")
        self.assertNotIn("231BB5FA", self.spy.text())

    def test_invalid_events_do_not_notify(self):
        self.assertFalse(self.send("gas", raw=2000))
        self.assertFalse(self.state.on_sensor_event({"type": "unknown", "ts": 1}))
        self.assertEqual(len(self.spy.calls), 1)  # only the link transition

    def test_link_notify_only_on_transitions(self):
        self.state.set_connected(True)
        self.state.set_connected(True)
        self.assertEqual([call["kind"] for call in self.spy.calls], ["link"])
        self.state.set_connected(False)
        self.assertEqual(self.spy.calls[-1]["value"], "disconnected")

    def test_dht_error_records_read_error(self):
        self.send("dht", error=1)
        self.assertEqual(self.spy.calls[-1], {"kind": "dht", "value": "read error",
                                              "age_seconds": 0})

    def test_fall_onset_recorded_once_per_edge(self):
        self.state.publish_vision(VisionResult("test", possible_fall=True))
        self.state.publish_vision(VisionResult("test", possible_fall=True))
        self.state.publish_vision(VisionResult("test", possible_fall=False))
        self.state.publish_vision(VisionResult("test", possible_fall=True))
        falls = [call for call in self.spy.calls if call.get("key") == "fall"]
        self.assertEqual(len(falls), 2)
        self.assertEqual(falls[0]["value"], "possible fall detected")

    def test_vision_error_status_is_recorded(self):
        self.state.set_vision_status("error", "AI processing failed")
        self.assertEqual(self.spy.calls[-1]["kind"], "vision")
        self.assertEqual(self.spy.calls[-1]["detail"], "AI processing failed")

    def test_broken_observer_does_not_break_state(self):
        def broken(**fields):
            raise RuntimeError("observer failed")
        state = StateStore(observers=(broken,))
        state.set_connected(True)
        self.assertTrue(state.on_sensor_event({"type": "gas", "ts": 1, "raw": 5}))
        self.assertEqual(state.snapshot()["sensors"]["gas_raw"]["value"], 5)


class ReconciliationHistoryTests(unittest.TestCase):
    def test_cached_samples_are_not_history(self):
        spy = ObserverSpy()
        state = StateStore(clock=lambda: 100, observers=(spy,))
        state.set_connected(True)
        event = {'type': 'gas', 'ts': 5000, 'sample_ts': 3000, 'raw': 200, 'aggregate_sample': True}
        state.on_sensor_event(event, age_seconds=2, replayed=True)
        state.on_sensor_event(dict(event, ts=6000), age_seconds=2)
        state.on_sensor_event(dict(event, ts=7000, sample_ts=7000), age_seconds=0)
        self.assertEqual([x['value'] for x in spy.calls if x['kind']=='gas'], ['200'])

    def test_motion_and_relay_edges_in_full_telemetry(self):
        spy = ObserverSpy()
        state = StateStore(clock=lambda: 100, observers=(spy,))
        for ts, motion, relay in ((1,0,0),(2,0,0),(3,1,1),(4,1,1),(5,0,1)):
            state.on_sensor_event({'type':'pir','ts':ts,'motion':motion,'aggregate_sample':True})
            state.on_sensor_event({'type':'relay','ts':ts,'on':relay,'aggregate_sample':True})
        self.assertEqual([x['value'] for x in spy.calls if x['kind']=='pir'], ['clear','motion','clear'])
        self.assertEqual([x['value'] for x in spy.calls if x['kind']=='relay'], ['off','on'])

    def test_policy_and_action_outcomes(self):
        from core.home import HomeEngine
        spy = ObserverSpy()
        state = StateStore(clock=lambda: 100, observers=(spy,))
        home = HomeEngine(state, clock=lambda: 100, arm_delay=0)
        home.request('arm', role='resident', verified=True)
        home.tick()
        home.request('door', role='resident', verified=True)
        home.tick()
        self.assertTrue(any(x.get('kind') == 'policy' and x.get('value') == 'armed' for x in spy.calls))
        blocked = [x for x in spy.calls if x.get('key') == 'door_unlock']
        self.assertEqual(len(blocked), 1)
        self.assertEqual(blocked[0]['value'], 'blocked')
        home.tick()
        self.assertEqual(len([x for x in spy.calls if x.get('key') == 'door_unlock']), 1)

    def test_gateway_snapshot_flag_is_distinct_from_new_events(self):
        import json
        from core.iot import IoTSensors
        def row(seq):
            return dict(seq=seq, device='esp8266-01', kind='event', session=1,
                        retained=False, truncated=False, received_at=100,
                        payload=json.dumps({'type':'rfid','ts':seq,'uid':'01020304'}))
        def request(op, **kwargs):
            result = dict(ok=True, instance='fixture', session=1, connected=True, last_seq=1)
            if op == 'snapshot':
                result['records'] = [row(1)]
            if op == 'events':
                result.update(records=[row(2)], reset=False, gap=False, next_after=2)
            return result
        reader = IoTSensors(request_fn=request, wall_clock=lambda:100)
        self.assertEqual(reader.read_event()['type'], 'rfid')
        self.assertTrue(reader.event_replayed)
        self.assertEqual(reader.read_event()['type'], 'rfid')
        self.assertFalse(reader.event_replayed)

    def test_periodic_sink_is_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            history = HistoryStore(Path(directory) / 'events.db')
            try:
                self.assertTrue(history.record_live(kind='gas', value='1'))
                self.assertFalse(history.record_live(kind='gas', value='2'))
                self.assertTrue(history.record_live(kind='dht', value='20'))
                self.assertTrue(history.record_live(kind='dht', value='read error'))
                self.assertTrue(history.record_live(kind='dht', value='20'))
                self.assertEqual(len(history.recent()), 4)
            finally:
                history.close()


if __name__ == '__main__':
    unittest.main()
