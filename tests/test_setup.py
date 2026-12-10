import json
import os
import tempfile
import unittest
from pathlib import Path

from core.state import StateStore
from Interfata.app import create_app
from Interfata.setup import SetupStore, ValidationError, validate


class SetupStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "setup.json"
        self.store = SetupStore(self.path)

    def test_save_then_verify(self):
        record = self.store.save("Vlad", "1234")
        self.assertEqual(record["name"], "Vlad")
        raw = self.path.read_text(encoding="utf-8")
        self.assertNotIn("1234", raw)  # PIN never stored in plaintext
        self.assertIn("scrypt$", json.loads(raw)["pin_hash"])
        self.assertTrue(self.store.verify("1234"))
        self.assertFalse(self.store.verify("0000"))
        self.assertFalse(self.store.verify(""))

    def test_file_permissions_are_owner_only(self):
        self.store.save("Vlad", "1234")
        if os.name == "posix":
            self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)

    def test_validation_rules(self):
        for name, pin in (("", "1234"), ("A" * 41, "1234"), ("Vlad", "12ab"),
                          ("Vlad", "123"), ("Vlad", "123456789"), ("Vlad", "")):
            with self.subTest(name=name, pin=pin):
                with self.assertRaises(ValidationError):
                    self.store.save(name, pin)
        self.assertFalse(self.path.exists())
        clean_name, clean_pin, errors = validate("  Ana Maria  ", "5678")
        self.assertEqual((clean_name, clean_pin, errors), ("Ana Maria", "5678", {}))

    def test_tampered_record_fails_verification(self):
        self.store.save("Vlad", "1234")
        record = json.loads(self.path.read_text(encoding="utf-8"))
        record["pin_hash"] = "scrypt$1$1$1$zz$zz"
        self.path.write_text(json.dumps(record), encoding="utf-8")
        self.assertFalse(self.store.verify("1234"))

    def test_missing_or_corrupt_record_reads_as_none(self):
        self.assertIsNone(self.store.load())
        self.assertFalse(self.store.verify("1234"))
        self.path.write_text("not json", encoding="utf-8")
        self.assertIsNone(self.store.load())


class SetupRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "setup.json"
        self.state = StateStore(demo=True)
        self.state.set_connected(True)
        self.client = create_app(self.state, setup_store=SetupStore(self.path)).test_client()

    def test_form_renders_for_both_views(self):
        for ua, expect_basic in (("Mozilla/5.0", False), ("Dillo/3.0.5", True)):
            with self.subTest(ua=ua):
                response = self.client.get("/setup", headers={"User-Agent": ua})
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"Operator name", response.data)
                if expect_basic:
                    self.assertNotIn(b"<script", response.data)

    def test_successful_setup_redirects_and_stores(self):
        response = self.client.post("/setup", data={"name": "Vlad", "pin": "1234",
                                                    "confirm": "1234"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(self.path.exists())
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["name"], "Vlad")

    def test_invalid_submissions_are_rejected_without_writing(self):
        cases = (
            {"name": "", "pin": "1234", "confirm": "1234"},
            {"name": "Vlad", "pin": "12ab", "confirm": "12ab"},
            {"name": "Vlad", "pin": "1234", "confirm": "5678"},
            {"name": "Vlad", "pin": "123", "confirm": "123"},
        )
        for data in cases:
            with self.subTest(data=data):
                response = self.client.post("/setup", data=data)
                self.assertEqual(response.status_code, 400)
                self.assertFalse(self.path.exists())

    def test_submitted_name_is_escaped_in_error_page(self):
        response = self.client.post("/setup", data={"name": "<script>x</script>",
                                                    "pin": "12ab", "confirm": "12ab"})
        self.assertNotIn(b"<script>x</script>", response.data)

    def test_setup_cannot_be_rerun_once_configured(self):
        self.client.post("/setup", data={"name": "Vlad", "pin": "1234", "confirm": "1234"})
        before = self.path.read_bytes()
        self.assertEqual(self.client.get("/setup").status_code, 302)
        response = self.client.post("/setup", data={"name": "Other", "pin": "9999",
                                                    "confirm": "9999"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.path.read_bytes(), before)

    def test_dashboard_unaffected_without_setup(self):
        # Setup stays optional for the read-only dashboard; gating is a later decision.
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertFalse(SetupStore(self.path).exists())


if __name__ == "__main__":
    unittest.main()
