import math
import unittest

from core.state import StateStore
from core.vision import HandSignal, VisionResult


class StateTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.state = StateStore(clock=lambda: self.now)
        self.state.set_connected(True)

    def send(self, kind, **fields):
        return self.state.on_sensor_event({"type": kind, "ts": int(self.now * 1000), **fields})

    def test_missing_is_unknown_not_zero_or_safe(self):
        snapshot = self.state.snapshot()
        self.assertEqual(snapshot["serial"]["status"], "waiting")
        self.assertIsNone(snapshot["sensors"]["gas_raw"]["value"])
        self.assertIsNone(snapshot["vision"]["possible_fall"])
        self.assertIsNone(snapshot["vision"]["people_count"])

    def test_zero_and_false_are_valid_readings(self):
        self.send("dht", temp=0, hum=0)
        self.send("gas", raw=0)
        self.send("pir", motion=0)
        self.send("relay", on=0)
        values = self.state.snapshot()["sensors"]
        self.assertEqual(values["temperature"]["value"], 0)
        self.assertEqual(values["gas_raw"]["value"], 0)
        self.assertIs(values["motion"]["value"], False)
        self.assertIs(values["relay_on"]["value"], False)

    def test_per_sensor_staleness_not_refreshed_by_other_events(self):
        self.send("dht", temp=22, hum=40)
        self.send("gas", raw=123)
        self.now = 9
        self.send("gas", raw=124)
        values = self.state.snapshot()["sensors"]
        self.assertEqual(values["temperature"]["status"], "stale")
        self.assertEqual(values["temperature"]["age_seconds"], 9)
        self.assertEqual(values["gas_raw"]["status"], "current")

    def test_change_only_readings_are_explicit_last_reports(self):
        self.send("pir", motion=1)
        self.now = 60
        self.send("gas", raw=100)
        motion = self.state.snapshot()["sensors"]["motion"]
        self.assertEqual(motion["status"], "last_reported")
        self.assertEqual(motion["age_seconds"], 60)
        self.now = 69
        self.assertEqual(self.state.snapshot()["sensors"]["motion"]["status"], "stale")

    def test_dht_error_clears_previous_values(self):
        self.send("dht", temp=22, hum=40)
        self.send("dht", error=1)
        values = self.state.snapshot()["sensors"]
        for key in ("temperature", "humidity"):
            self.assertIsNone(values[key]["value"])
            self.assertEqual(values[key]["status"], "error")

    def test_disconnect_and_new_session_and_boot(self):
        self.send("relay", on=1)
        self.state.set_connected(False)
        self.assertEqual(self.state.snapshot()["sensors"]["relay_on"]["status"], "disconnected")
        self.state.set_connected(True)
        self.assertIsNone(self.state.snapshot()["sensors"]["relay_on"]["value"])
        self.send("pir", motion=1)
        self.send("boot")
        self.assertIsNone(self.state.snapshot()["sensors"]["motion"]["value"])

    def test_invalid_input_never_refreshes_good_values(self):
        self.send("gas", raw=123)
        self.now = 10
        bad_events = [
            None, [], {}, {"type": "boot", "ts": -1},
            {"type": "unknown", "ts": 1},
            {"type": "dht", "ts": 1, "temp": math.nan, "hum": 20},
            {"type": "dht", "ts": 1, "temp": 10**500, "hum": 20},
            {"type": "dht", "ts": 1, "temp": 20, "hum": 101},
            {"type": "dht", "ts": 1, "temp": True, "hum": 20},
            {"type": "dht", "ts": 1, "temp": "20", "hum": 20},
            {"type": "dht", "ts": 1, "error": "yes"},
            {"type": "gas", "ts": 1, "raw": 1024},
            {"type": "gas", "ts": 1, "raw": 1.5},
            {"type": "gas", "ts": 1, "raw": True},
            {"type": "pir", "ts": 1, "motion": "0"},
            {"type": "relay", "ts": 1, "on": 2},
            {"type": "rfid", "ts": 1, "uid": "<script>"},
        ]
        for event in bad_events:
            with self.subTest(event=str(event)[:80]):
                self.assertFalse(self.state.on_sensor_event(event))
        snapshot = self.state.snapshot()
        self.assertEqual(snapshot["serial"]["status"], "stale")
        self.assertEqual(snapshot["sensors"]["gas_raw"]["value"], 123)

    def test_uid_is_not_retained(self):
        self.send("rfid", uid="231BB5FA")
        self.assertNotIn("231BB5FA", str(self.state.snapshot()))
        self.assertIs(self.state.snapshot()["sensors"]["rfid_seen"]["value"], True)

    def test_vision_expiry_and_partial_features(self):
        self.state.publish_vision(VisionResult("test", hand_signals=(), people_count=0))
        vision = self.state.snapshot()["vision"]
        self.assertEqual(vision["people_count"], 0)
        self.assertIsNone(vision["possible_fall"])
        self.assertEqual(vision["status"], "current")
        self.now = 6
        self.assertEqual(self.state.snapshot()["vision"]["status"], "stale")

    def test_vision_validation(self):
        for count in (-1, True, 101, 2.5):
            with self.subTest(count=count), self.assertRaises(ValueError):
                VisionResult("test", people_count=count)
        for confidence in (math.inf, math.nan, -1, 10**500):
            with self.assertRaises(ValueError):
                HandSignal("Palm", confidence)
        with self.assertRaises(ValueError):
            VisionResult("test", possible_fall="false")
        with self.assertRaises(ValueError):
            VisionResult("test", hand_signals=[])

    def test_snapshot_is_detached_from_store(self):
        self.state.publish_vision(VisionResult("test", hand_signals=(HandSignal("Palm", .9),)))
        snapshot = self.state.snapshot()
        snapshot["vision"]["hand_signals"][0]["label"] = "Changed"
        self.assertEqual(self.state.snapshot()["vision"]["hand_signals"][0]["label"], "Palm")


if __name__ == "__main__":
    unittest.main()
