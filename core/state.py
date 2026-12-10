"""Bounded, thread-safe latest-value cache fed by acquisition events."""

from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
from threading import Lock
import hashlib
import hmac
import logging
import time
import math

from core.telemetry import readings_from_event
from core.vision import VisionResult

SENSOR_KEYS = ("temperature", "humidity", "gas_raw", "motion", "rfid_seen", "relay_on")
PERIODIC_TTL = {"temperature": 8, "humidity": 8, "gas_raw": 5}
LINK_TTL = 8
VISION_TTL = 5
# How long after a scan the card may be used to start a local (loopback) session.
CARD_FINGERPRINT_TTL = 15


class StateStore:
    def __init__(self, *, demo=False, clock=time.monotonic, source='serial',
                 observers=()):
        self.demo = demo
        self.source = 'demo' if demo else source
        self._clock = clock
        self._observers = tuple(observers)
        for observer in self._observers:
            if not callable(observer):
                raise TypeError("Observers must be callable")
        self._lock = Lock()
        self._connected = False
        self._last_event = None
        self._readings = {}
        self._vision = None
        self._vision_at = None
        self._vision_status = 'unavailable'
        self._vision_message = 'AI processing is disabled'
        # RFID local-login support: the key is the per-install pepper from the
        # operator setup record. Only an HMAC fingerprint of the UID is kept,
        # never the UID itself; the public snapshot still shows presence only.
        self._card_key = None
        self._last_card_fp = None
        self._last_card_at = None

    def set_card_key(self, key):
        """Install the per-install pepper used to fingerprint scanned cards."""
        if not isinstance(key, (bytes, bytearray)) or len(key) < 16:
            raise ValueError("Card key must be at least 16 bytes")
        with self._lock:
            self._card_key = bytes(key)

    def last_card_fingerprint(self, max_age=CARD_FINGERPRINT_TTL):
        """HMAC fingerprint of the most recently scanned card, if still fresh."""
        with self._lock:
            if self._last_card_fp is None or self._card_key is None:
                return None
            if self._clock() - self._last_card_at > max_age:
                return None
            return self._last_card_fp

    def set_connected(self, connected):
        transition = None
        with self._lock:
            # A new acquisition session must not revive old PIR/relay data.
            if connected and not self._connected:
                self._readings.clear()
                self._last_event = None
            if bool(connected) != self._connected:
                transition = bool(connected)
            self._connected = connected
        if transition is not None:
            self._notify(kind="link",
                         value="connected" if transition else "disconnected")

    def _notify(self, **fields):
        for observer in self._observers:
            try:
                observer(**fields)
            except Exception:
                logging.exception("State observer failed")

    def on_sensor_event(self, event, *, age_seconds=0):
        """Acquisition callback. Invalid events do not refresh timestamps."""
        try:
            updates = readings_from_event(event)
        except ValueError:
            return False
        if (type(age_seconds) not in (int, float) or not math.isfinite(age_seconds)
                or age_seconds < 0):
            return False
        with self._lock:
            now = self._clock() - age_seconds
            if event["type"] == "boot":
                self._readings.clear()
            for key, value in updates.items():
                if key in self._readings and self._readings[key]['at'] > now:
                    continue
                self._readings[key] = {"value": value, "at": now,
                                       "error": event["type"] == "dht" and value is None}
            if event["type"] == "rfid" and self._card_key is not None:
                uid = event.get("uid")
                if isinstance(uid, str):
                    self._last_card_fp = hmac.new(self._card_key, uid.encode("ascii"),
                                                  hashlib.sha256).hexdigest()
                    self._last_card_at = self._clock()  # receipt time, not event time
            self._last_event = now if self._last_event is None else max(self._last_event, now)
            notification = self._event_notification(event, updates)
        if notification is not None:
            notification["age_seconds"] = age_seconds
            self._notify(**notification)
        return True

    @staticmethod
    def _event_notification(event, updates):
        """Human-readable summary of an admitted event; RFID UIDs never included."""
        kind = event["type"]
        if kind == "dht":
            if event.get("error") == 1:
                return {"kind": kind, "value": "read error"}
            return {"kind": kind,
                    "value": f"{updates['temperature']:.1f} \u00b0C \u00b7 {updates['humidity']:.0f} %"}
        if kind == "gas":
            return {"kind": kind, "value": str(updates["gas_raw"])}
        if kind == "pir":
            return {"kind": kind, "value": "motion" if updates["motion"] else "clear"}
        if kind == "relay":
            return {"kind": kind, "value": "on" if updates["relay_on"] else "off"}
        if kind == "rfid":
            return {"kind": kind, "value": "card scanned"}
        if kind == "boot":
            return {"kind": kind, "value": "device reboot"}
        return None

    def set_vision_status(self, status, message):
        if status not in ('starting', 'error', 'unavailable'):
            raise ValueError('Invalid vision lifecycle status')
        with self._lock:
            self._vision_status, self._vision_message = status, message
        if status == 'error':
            self._notify(kind='vision', key='status', value='error', detail=message)

    def publish_vision(self, result: VisionResult, *, captured_at=None):
        """Publish a result; optional monotonic frame time includes inference age.

        For piped capture, this is camera-pipe receipt time, not exposure time.
        """
        if not isinstance(result, VisionResult):
            raise TypeError("Expected VisionResult")
        with self._lock:
            now = self._clock()
            if captured_at is not None and (type(captured_at) not in (int, float)
                    or not 0 <= captured_at <= now or not math.isfinite(captured_at)):
                raise ValueError('Frame time must be finite, monotonic and not in the future')
            previous_fall = self._vision['possible_fall'] if self._vision else None
            self._vision = asdict(result)
            self._vision_at = now if captured_at is None else captured_at
            self._vision_status, self._vision_message = 'current', None
            fall_onset = result.possible_fall is True and previous_fall is not True
        if fall_onset:
            self._notify(kind='vision', key='fall', value='possible fall detected')

    def snapshot(self):
        with self._lock:
            now = self._clock()
            link_age = None if self._last_event is None else max(0, now - self._last_event)
            if not self._connected:
                link_status = "disconnected"
            elif link_age is None:
                link_status = "waiting"
            else:
                link_status = "current" if link_age <= LINK_TTL else "stale"
            sensors = {}
            for key in SENSOR_KEYS:
                reading = self._readings.get(key)
                age = None if reading is None else max(0, now - reading["at"])
                status = "unavailable"
                if reading:
                    if reading["error"]:
                        status = "error"
                    elif link_status != "current":
                        status = "disconnected" if not self._connected else "stale"
                    elif key in PERIODIC_TTL:
                        status = "current" if age <= PERIODIC_TTL[key] else "stale"
                    else:
                        # PIR/relay only emit on change; a heartbeat is not a sample.
                        status = "last_reported"
                sensors[key] = {"value": reading["value"] if reading else None,
                                "status": status, "age_seconds": self._age(age)}
            vision_age = None if self._vision_at is None else max(0, now - self._vision_at)
            vision = deepcopy(self._vision) if self._vision else {
                "source": None, "hand_signals": None,
                "possible_fall": None, "people_count": None}
            status = self._vision_status
            if status == 'current' and vision_age > VISION_TTL:
                status = 'stale'
            vision.update(status=status, message=self._vision_message,
                          age_seconds=self._age(vision_age))
            return {"demo": self.demo,
                    "sensor_source": self.source,
                    "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "link": {"status": link_status, "age_seconds": self._age(link_age)},
                    "serial": {"status": link_status, "age_seconds": self._age(link_age)},
                    "sensors": sensors, "vision": vision}

    @staticmethod
    def _age(value):
        return None if value is None else round(value, 1)
