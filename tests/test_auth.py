import json
import tempfile
import unittest
from pathlib import Path

from core.state import StateStore
from Interfata.app import create_app
from Interfata.auth import COOKIE_NAME, FailureLimiter, SessionStore
from Interfata.setup import SetupStore

CARD_UID = "A1B2C3D4"


def make_client(test, *, with_card=True):
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    path = Path(tmp.name) / "setup.json"
    state = StateStore(demo=True)
    state.set_connected(True)
    setup = SetupStore(path)
    app = create_app(state, setup_store=setup,
                     limiter=FailureLimiter(max_failures=3, window_seconds=300),
                     sessions=SessionStore(ttl_seconds=3600))
    client = app.test_client()
    if with_card:
        # Simulate the card being tapped at the reader before setup submission.
        state.set_card_key(b"0" * 16)  # placeholder; real pepper set below
        state.on_sensor_event({"ts": 0, "type": "rfid", "uid": CARD_UID})
        # The fingerprint must be computed under the pepper that save() generates,
        # so do the tap after saving by re-seeding: simpler to register via a
        # second pass — instead, submit setup without card, then compute the
        # fingerprint under the stored pepper and patch the record.
        resp = client.post("/setup", data={"name": "Vlad", "pin": "1234",
                                           "confirm": "1234"})
        assert resp.status_code == 302, resp.status_code
        import hashlib, hmac
        record = json.loads(path.read_text(encoding="utf-8"))
        fp = hmac.new(bytes.fromhex(record["pepper"]), CARD_UID.encode(),
                      hashlib.sha256).hexdigest()
        record["card_hmac"] = fp
        path.write_text(json.dumps(record), encoding="utf-8")
        state.set_card_key(bytes.fromhex(record["pepper"]))
        state.on_sensor_event({"ts": 0, "type": "rfid", "uid": CARD_UID})
    else:
        resp = client.post("/setup", data={"name": "Vlad", "pin": "1234",
                                           "confirm": "1234"})
        assert resp.status_code == 302
    return client, state, path


class GateTests(unittest.TestCase):
    def test_before_setup_everything_open(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        client = create_app(StateStore(demo=True),
                            setup_store=SetupStore(Path(tmp.name) / "s.json")).test_client()
        self.assertEqual(client.get("/").status_code, 200)
        self.assertEqual(client.get("/setup").status_code, 200)
        self.assertEqual(client.get("/api/state").status_code, 200)

    def test_after_setup_modern_gets_redirected_to_login(self):
        client, _, _ = make_client(self)
        response = client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/login")
        self.assertEqual(client.get("/api/state").status_code, 401)
        self.assertEqual(client.get("/api/state").json, {"error": "authentication required"})

    def test_dillo_gets_basic_challenge_not_redirect(self):
        client, _, _ = make_client(self)
        response = client.get("/", headers={"User-Agent": "Dillo/3.0.5"})
        self.assertEqual(response.status_code, 401)
        self.assertIn("Basic", response.headers["WWW-Authenticate"])
        # Basic with name+PIN still works for Dillo
        self.assertEqual(client.get("/", headers={"User-Agent": "Dillo/3.0.5"},
                                    auth=("Vlad", "1234")).status_code, 200)


class PinLoginTests(unittest.TestCase):
    def test_pin_login_sets_cookie_and_grants_access(self):
        client, _, _ = make_client(self)
        response = client.post("/login", data={"name": "Vlad", "pin": "1234"})
        self.assertEqual(response.status_code, 302)
        cookie = response.headers.get("Set-Cookie", "")
        self.assertIn(COOKIE_NAME, cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        self.assertEqual(client.get("/").status_code, 200)
        self.assertEqual(client.get("/api/state").status_code, 200)
        self.assertIn("Vlad", client.get("/").text)

    def test_pin_session_works_from_remote_address(self):
        client, _, _ = make_client(self)
        client.post("/login", data={"name": "Vlad", "pin": "1234"})
        response = client.get("/", environ_overrides={"REMOTE_ADDR": "10.134.86.50"})
        self.assertEqual(response.status_code, 200)

    def test_wrong_pin_rejected_and_counted(self):
        client, _, _ = make_client(self)
        for _ in range(3):
            response = client.post("/login", data={"name": "Vlad", "pin": "9999"})
            self.assertEqual(response.status_code, 401)
        self.assertEqual(client.post("/login", data={"name": "Vlad", "pin": "1234"}).status_code, 429)

    def test_logout_revokes_session(self):
        client, _, _ = make_client(self)
        client.post("/login", data={"name": "Vlad", "pin": "1234"})
        self.assertEqual(client.get("/").status_code, 200)
        self.assertEqual(client.post("/logout").status_code, 302)
        response = client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/login")


class CardLoginTests(unittest.TestCase):
    def test_card_login_from_loopback_creates_local_session(self):
        client, state, _ = make_client(self)
        response = client.post("/login/card")  # test client remote_addr is 127.0.0.1
        self.assertEqual(response.status_code, 302)
        self.assertEqual(client.get("/").status_code, 200)

    def test_card_session_rejected_from_remote_address(self):
        client, state, _ = make_client(self)
        client.post("/login/card")
        response = client.get("/", environ_overrides={"REMOTE_ADDR": "10.134.86.50"})
        self.assertEqual(response.status_code, 302)  # back to /login
        self.assertEqual(response.headers["Location"], "/login")

    def test_card_login_rejected_from_remote_address(self):
        client, _, _ = make_client(self)
        response = client.post("/login/card", environ_overrides={"REMOTE_ADDR": "10.134.86.50"})
        self.assertEqual(response.status_code, 403)

    def test_unregistered_card_rejected(self):
        client, state, _ = make_client(self)
        state.on_sensor_event({"ts": 0, "type": "rfid", "uid": "FFEEDDCC"})
        response = client.post("/login/card")
        self.assertEqual(response.status_code, 401)

    def test_stale_scan_rejected(self):
        client, state, _ = make_client(self)
        clock = [1000.0]
        state._clock = lambda: clock[0]
        state.on_sensor_event({"ts": 0, "type": "rfid", "uid": CARD_UID})
        clock[0] += 60
        response = client.post("/login/card")
        self.assertEqual(response.status_code, 401)

    def test_uid_never_in_record_or_snapshot(self):
        client, state, path = make_client(self)
        raw = path.read_text(encoding="utf-8")
        self.assertNotIn(CARD_UID, raw)
        self.assertNotIn(CARD_UID.lower(), raw)
        data = client.get("/api/state").json
        self.assertNotIn(CARD_UID, json.dumps(data))


class SetupTests(unittest.TestCase):
    def test_setup_rejects_rerun_and_bad_input(self):
        client, _, path = make_client(self)
        before = path.read_bytes()
        self.assertEqual(client.get("/setup").status_code, 302)  # authenticated? no -> login
        # unauthenticated POST is gated; use Basic to reach the 409
        response = client.post("/setup", data={"name": "X", "pin": "9999", "confirm": "9999"},
                               auth=("Vlad", "1234"))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(path.read_bytes(), before)

    def test_card_registration_requires_recent_scan(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "s.json"
        state = StateStore(demo=True)
        state.set_card_key(b"0" * 16)
        client = create_app(state, setup_store=SetupStore(path)).test_client()
        response = client.post("/setup", data={"name": "Vlad", "pin": "1234",
                                               "confirm": "1234", "register_card": "1"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("No card scanned", response.text)
        self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
