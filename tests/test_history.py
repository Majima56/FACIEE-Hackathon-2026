import tempfile
import unittest
from pathlib import Path

from core.history import HistoryStore
from core.state import StateStore
from core.vision import VisionResult
from Interfata.app import create_app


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


class HistoryWebTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.history = HistoryStore(Path(self._tmp.name) / "history.db")
        self.state = StateStore(demo=True, observers=(self.history.record,))
        self.state.set_connected(True)
        self.state.on_sensor_event({"ts": 0, "type": "dht", "temp": 22.5, "hum": 40})
        self.state.on_sensor_event({"ts": 0, "type": "gas", "raw": 500})
        self.state.publish_vision(VisionResult("test", hand_signals=(), people_count=0))
        self.app = create_app(self.state, history=self.history)
        self.client = self.app.test_client()

    def tearDown(self):
        self.history.close()
        self._tmp.cleanup()

    def test_history_page_lists_recent_events(self):
        response = self.client.get("/history")
        self.assertEqual(response.status_code, 200)
        self.assertIn("22.5 \u00b0C \u00b7 40 %", response.text)
        self.assertIn("500", response.text)

    def test_history_kind_filter(self):
        response = self.client.get("/history?kind=dht")
        self.assertIn("22.5", response.text)
        self.assertNotIn("<td>500</td>", response.text)

    def test_history_pagination_link(self):
        for index in range(55):
            self.state.on_sensor_event({"ts": index, "type": "pir", "motion": index % 2})
        response = self.client.get("/history")
        self.assertIn("Older events", response.text)
        rows = response.text.count("<tr>")
        self.assertLessEqual(rows, 52)

    def test_api_history_json_and_validation(self):
        data = self.client.get("/api/history?limit=1").json
        self.assertEqual(len(data["events"]), 1)
        self.assertEqual(data["events"][0]["kind"], "gas")
        self.assertEqual(self.client.get("/api/history?limit=x").status_code, 400)
        self.assertEqual(self.client.get("/api/history?before=0").status_code, 400)

    def test_disabled_history_is_graceful(self):
        app = create_app(StateStore(demo=True))
        client = app.test_client()
        response = client.get("/history")
        self.assertEqual(response.status_code, 200)
        self.assertIn("disabled", response.text)
        self.assertEqual(client.get("/api/history").status_code, 404)

    def test_history_output_is_escaped(self):
        self.history.record(kind="vision", key="status", value="error",
                            detail='<script>alert("x")</script>')
        response = self.client.get("/history")
        self.assertNotIn("<script>alert", response.text)
        self.assertIn("&lt;script&gt;", response.text)


if __name__ == "__main__":
    unittest.main()
