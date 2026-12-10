from html.parser import HTMLParser
import unittest

from core.state import StateStore
from core.vision import HandSignal, VisionResult
from Interfata.app import create_app


class Tags(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class WebTests(unittest.TestCase):
    def setUp(self):
        self.state = StateStore(demo=True)
        self.state.set_connected(True)
        self.state.on_sensor_event({"ts": 0, "type": "dht", "temp": 0, "hum": 0})
        self.state.publish_vision(VisionResult("test", hand_signals=(), possible_fall=False, people_count=0))
        self.app = create_app(self.state, protect=False)
        self.client = self.app.test_client()

    def test_default_and_dillo_selection_and_overrides(self):
        for url, ua, basic in (
            ("/", "Mozilla/5.0", False),
            ("/", "Dillo/3.0.5", True),
            ("/", "dillo/3.0.5", True),
            ("/?view=basic", "Mozilla/5.0", True),
            ("/?view=modern", "Dillo/3.0.5", False),
        ):
            with self.subTest(url=url, ua=ua):
                response = self.client.get(url, headers={"User-Agent": ua})
                self.assertEqual(response.status_code, 200)
                tags = Tags(response.text).tags
                self.assertEqual(any(t == "script" for t, _ in tags), not basic)
                self.assertIn("User-Agent", response.headers["Vary"])
                self.assertIn("no-store", response.headers["Cache-Control"])
                self.assertIn("simulated", response.text)

    def test_both_views_use_the_same_data_and_keep_zero(self):
        for ua in ("Dillo/3.0.5", "Mozilla/5.0"):
            html = self.client.get("/", headers={"User-Agent": ua}).text
            for value in ("0.0", "None detected", "People in frame", "Fall detection", "Hand signals"):
                self.assertIn(value, html)
        data = self.client.get("/api/state").json
        self.assertEqual(data["sensors"]["temperature"]["value"], 0)
        self.assertEqual(data["presentation"]["vision_cards"][2]["value"], "0")

    def test_no_hardware_or_models_started_by_requests(self):
        # App creation works with an empty store and never creates a producer.
        client = create_app(protect=False).test_client()
        for _ in range(3):
            self.assertEqual(client.get("/").status_code, 200)
            self.assertEqual(client.get("/api/state").json["serial"]["status"], "disconnected")
            self.assertIsNone(client.get("/api/state").json["vision"]["people_count"])

    def test_no_write_or_relay_routes(self):
        self.assertEqual(self.client.post("/api/state", json={"relay": True}).status_code, 405)
        self.assertEqual(self.client.post("/api/releu").status_code, 404)
        self.assertEqual(self.client.get("/api/releu").status_code, 404)

    def test_untrusted_labels_are_escaped_in_both_templates(self):
        payload = '<script>alert("test")</script>'
        self.state.publish_vision(VisionResult(payload, hand_signals=(HandSignal(payload, .9),)))
        for ua in ("Dillo/3.0.5", "Mozilla/5.0"):
            html = self.client.get("/", headers={"User-Agent": ua}).text
            self.assertNotIn(payload, html)
            self.assertIn("&lt;script&gt;", html)

    def test_basic_has_no_modern_dependencies(self):
        response = self.client.get("/?view=basic")
        tags = Tags(response.text).tags
        self.assertFalse(any(t in ("script", "video", "canvas", "iframe") for t, _ in tags))
        self.assertFalse(any(t == "meta" and a.get("http-equiv", "").lower() == "refresh" for t, a in tags))
        with self.client.get("/static/basic.css") as response:
            css = response.text
        self.assertNotIn("display: grid", css)
        self.assertNotIn("display: flex", css)
        self.assertTrue(any(t == "form" and a.get("method") == "get" for t, a in tags))

    def test_assets_and_security_headers(self):
        for path in ("/static/dashboard.js", "/static/dashboard.css", "/static/basic.css"):
            with self.client.get(path) as response:
                self.assertEqual(response.status_code, 200)
                self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
                self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")

    def test_stale_fall_does_not_get_current_attention(self):
        clock = [0]
        state = StateStore(clock=lambda: clock[0])
        state.publish_vision(VisionResult("test", possible_fall=True))
        client = create_app(state, protect=False).test_client()
        self.assertTrue(client.get("/api/state").json["presentation"]["vision_cards"][1]["attention"])
        clock[0] = 10
        self.assertFalse(client.get("/api/state").json["presentation"]["vision_cards"][1]["attention"])


if __name__ == "__main__":
    unittest.main()
