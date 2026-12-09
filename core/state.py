"""Bounded, thread-safe latest-value cache fed by acquisition events."""

from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
from threading import Lock
import time

from core.telemetry import readings_from_event
from core.vision import VisionResult

SENSOR_KEYS = ("temperature", "humidity", "gas_raw", "motion", "rfid_seen", "relay_on")
PERIODIC_TTL = {"temperature": 8, "humidity": 8, "gas_raw": 5}
SERIAL_TTL = 8
VISION_TTL = 5


class StateStore:
    def __init__(self, *, demo=False, clock=time.monotonic):
        self.demo = demo
        self._clock = clock
        self._lock = Lock()
        self._connected = False
        self._last_event = None
        self._readings = {}
        self._vision = None
        self._vision_at = None

    def set_connected(self, connected):
        with self._lock:
            # A new serial session must not revive old change-only PIR/relay data.
            if connected and not self._connected:
                self._readings.clear()
                self._last_event = None
            self._connected = connected

    def on_sensor_event(self, event):
        """Acquisition callback. Invalid events do not refresh timestamps."""
        try:
            updates = readings_from_event(event)
        except ValueError:
            return False
        with self._lock:
            now = self._clock()
            if event["type"] == "boot":
                self._readings.clear()
            for key, value in updates.items():
                self._readings[key] = {"value": value, "at": now,
                                       "error": event["type"] == "dht" and value is None}
            self._last_event = now
        return True

    def publish_vision(self, result: VisionResult):
        """Future in-process camera worker calls this per processed frame."""
        if not isinstance(result, VisionResult):
            raise TypeError("Expected VisionResult")
        with self._lock:
            self._vision = asdict(result)
            self._vision_at = self._clock()

    def snapshot(self):
        with self._lock:
            now = self._clock()
            link_age = None if self._last_event is None else max(0, now - self._last_event)
            if not self._connected:
                link_status = "disconnected"
            elif link_age is None:
                link_status = "waiting"
            else:
                link_status = "current" if link_age <= SERIAL_TTL else "stale"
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
            vision.update(status=("unavailable" if vision_age is None else
                                  "current" if vision_age <= VISION_TTL else "stale"),
                          age_seconds=self._age(vision_age))
            return {"demo": self.demo,
                    "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "serial": {"status": link_status, "age_seconds": self._age(link_age)},
                    "sensors": sensors, "vision": vision}

    @staticmethod
    def _age(value):
        return None if value is None else round(value, 1)
