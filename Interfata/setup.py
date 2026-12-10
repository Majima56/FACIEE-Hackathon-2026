"""First-run operator setup storage: name, PIN and optional RFID card.

The PIN is never stored in plaintext; only a salted scrypt hash is written.
The optional RFID credential is stored as HMAC-SHA256 of the card UID under a
per-install random pepper, so the record never contains a usable UID and the
dashboard state never does either. The file lives outside the repository by
default so credentials never enter version control. Constructing a SetupStore
performs no disk access; reads and writes happen only on explicit calls.
"""

import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_PATH = Path.home() / ".config" / "hearth" / "setup.json"

# Interactive-auth scrypt parameters; 32 MiB per hash on a Pi 4 is acceptable.
# maxmem must exceed OpenSSL's 32 MiB default or scrypt raises "memory limit exceeded".
_SCRYPT_N = 2 ** 15
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_MAXMEM = 64 * 1024 * 1024

NAME_MAX = 40
PIN_MIN = 4
PIN_MAX = 8
_PIN_RE = re.compile(r"\d{%d,%d}" % (PIN_MIN, PIN_MAX))
_CARD_FP_RE = re.compile(r"[0-9a-f]{64}")


class ValidationError(ValueError):
    """Raised with a {field: message} mapping when submitted data is invalid."""

    def __init__(self, errors):
        super().__init__("; ".join(errors.values()))
        self.errors = errors


def validate(name, pin):
    """Return cleaned (name, pin, errors); errors maps field -> message."""
    errors = {}
    name = (name or "").strip()
    pin = (pin or "").strip()
    if not name:
        errors["name"] = "Please enter a name."
    elif len(name) > NAME_MAX:
        errors["name"] = f"The name must be at most {NAME_MAX} characters."
    if not _PIN_RE.fullmatch(pin):
        errors["pin"] = f"The PIN must be {PIN_MIN}–{PIN_MAX} digits."
    return name, pin, errors


def _hash_pin(pin):
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(pin.encode("utf-8"), salt=salt,
                            n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P,
                            maxmem=_SCRYPT_MAXMEM)
    return "scrypt$%d$%d$%d$%s$%s" % (_SCRYPT_N, _SCRYPT_R, _SCRYPT_P,
                                      salt.hex(), digest.hex())


class SetupStore:
    """Reads and writes the single setup record; path overridable for tests."""

    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path).expanduser()

    def exists(self):
        return self.path.is_file()

    def load(self):
        try:
            record = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if (not isinstance(record, dict) or "name" not in record
                or "pin_hash" not in record or "pepper" not in record):
            return None
        return record

    def save(self, name, pin, card_fingerprint=None):
        """Validate, then atomically write the record with owner-only permissions.

        `card_fingerprint` is the HMAC-SHA256 of the operator's card UID under
        the freshly generated pepper; the raw UID is never written anywhere.
        """
        name, pin, errors = validate(name, pin)
        if errors:
            raise ValidationError(errors)
        if card_fingerprint is not None and not _CARD_FP_RE.fullmatch(card_fingerprint):
            raise ValidationError({"card": "Invalid card fingerprint."})
        record = {"version": 2, "name": name, "pin_hash": _hash_pin(pin),
                  "pepper": secrets.token_bytes(16).hex(),
                  "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        if card_fingerprint is not None:
            record["card_hmac"] = card_fingerprint
        self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(record, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)
        return record

    @staticmethod
    def verify_pin_hash(pin, pin_hash):
        try:
            _, n, r, p, salt_hex, hash_hex = pin_hash.split("$")
            digest = hashlib.scrypt((pin or "").strip().encode("utf-8"),
                                    salt=bytes.fromhex(salt_hex),
                                    n=int(n), r=int(r), p=int(p),
                                    maxmem=_SCRYPT_MAXMEM)
        except (ValueError, TypeError):
            return False
        return hmac.compare_digest(digest, bytes.fromhex(hash_hex))

    def verify(self, pin):
        record = self.load()
        if record is None or not (pin or "").strip():
            return False
        return self.verify_pin_hash(pin, record["pin_hash"])
