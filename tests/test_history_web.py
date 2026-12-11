import tempfile
import unittest
from pathlib import Path
from core.history import HistoryStore
from core.state import StateStore
from core.vision import VisionResult
from Interfata.app import create_app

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
        self.assertIn("Evenimente mai vechi", response.text)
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
        self.assertIn("dezactivat", response.text)
        self.assertEqual(client.get("/api/history").status_code, 404)

    def test_history_output_is_escaped(self):
        self.history.record(kind="vision", key="status", value="error",
                            detail='<script>alert("x")</script>')
        response = self.client.get("/history")
        self.assertNotIn("<script>alert", response.text)
        self.assertIn("&lt;script&gt;", response.text)


if __name__ == "__main__":
    unittest.main()
