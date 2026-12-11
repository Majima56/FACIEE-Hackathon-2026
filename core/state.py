"""Bounded, thread-safe latest-value cache fed by acquisition events."""

from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
from threading import Lock
import time
import math
import logging

from core.telemetry import readings_from_event
from core.vision import VisionResult

SENSOR_KEYS = ("temperature", "humidity", "gas_raw", "motion", "rfid_seen", "relay_on")
PERIODIC_TTL = {"temperature": 8, "humidity": 8, "gas_raw": 5}
LINK_TTL = 8
VISION_TTL = 5


class StateStore:
    def __init__(self, *, demo=False, clock=time.monotonic, source='disabled', observers=()):
        self.demo = demo
        self.source = 'demo' if demo else source
        self._clock = clock
        self._observers = tuple(observers)
        if not all(callable(o) for o in self._observers):
            raise TypeError("Observers must be callable")
        self._history_samples = {}
        self._lock = Lock()
        self._connected = False
        self._last_event = None
        self._link_message = None
        self._transport = {'available': False, 'broker_connected': False, 'condition': 'unavailable'}
        self._telemetry_at = None
        self._readings = {}
        self._calibration = {'temperature_offset': 0.0, 'humidity_offset': 0.0, 'gas_reference': None}
        self._periodic_ttl = dict(PERIODIC_TTL)
        self._link_ttl = LINK_TTL
        self._software = None
        self._vision = None
        self._vision_at = None
        self._vision_status = 'unavailable'
        self._vision_message = 'AI processing is disabled'

    def set_connected(self, connected):
        with self._lock:
            transition = bool(connected) != self._connected
            # A new acquisition session must not revive old PIR/relay data.
            if connected and not self._connected:
                self._readings.clear()
                self._last_event = None
                self._history_samples.clear()
            self._connected = bool(connected)
        if transition:
            self.notify_history(kind="link", value="connected" if connected else "disconnected")

    def notify_history(self, **fields):
        for observer in self._observers:
            try:
                observer(**fields)
            except Exception:
                logging.exception("State observer failed")

    def on_sensor_event(self, event, *, age_seconds=0, replayed=False):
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
            kind = event["type"]
            if kind == "boot":
                self._readings.clear()
                self._history_samples.clear()
            notification = self._event_notification(event, updates)
            # A recovery snapshot is a cache fill, never an additional event.
            # For periodic samples, deduplicate using the actual board sample uptime.
            older = any(self._readings[k]["at"] > now for k in updates if k in self._readings)
            if kind in ("dht", "gas"):
                sample = event.get("sample_ts", event["ts"])
                previous = self._history_samples.get(kind)
                if previous == sample or older or (event.get("aggregate_sample") and "sample_ts" not in event):
                    notification = None
                else:
                    self._history_samples[kind] = sample
            elif kind in ("pir", "relay"):
                # iot-2 reports these in the full telemetry envelope, not as
                # individual periodic events. Record the first live value and edges.
                value = next(iter(updates.values()))
                if older or self._history_samples.get(kind) == value:
                    notification = None
                elif not replayed:
                    self._history_samples[kind] = value
            if replayed:
                notification = None
            for key, value in updates.items():
                if key in self._readings and self._readings[key]['at'] > now:
                    continue
                self._readings[key] = {"value": value, "at": now,
                                       "error": event["type"] == "dht" and value is None}
            self._last_event = now if self._last_event is None else max(self._last_event, now)
        if notification is not None:
            self.notify_history(**notification, age_seconds=age_seconds)
        return True

    @staticmethod
    def _event_notification(event, updates):
        """Human-readable summary of an admitted event; RFID UIDs never included."""
        kind = event["type"]
        if kind == "dht":
            if updates["temperature"] is None:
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

    def set_link_message(self, message):
        """Store an adapter-owned explanation; never pass raw device payloads."""
        with self._lock:
            self._link_message = message

    def set_transport(self, *, available, broker_connected, condition, telemetry_age=None):
        with self._lock:
            self._transport = dict(available=available, broker_connected=broker_connected, condition=condition)
            self._telemetry_at = None if telemetry_age is None else self._clock() - telemetry_age

    def measurement_packets_stale(self):
        with self._lock:
            return self._telemetry_at is not None and self._clock() - self._telemetry_at > self._link_ttl

    def set_calibration(self, calibration):
        with self._lock:
            self._calibration = dict(calibration)

    def set_sample_intervals(self, dht_ms, gas_ms, telemetry_ms):
        with self._lock:
            self._link_ttl = max(LINK_TTL, telemetry_ms / 1000 * 3 + 2)
            self._periodic_ttl = {
                'temperature': max(8, max(dht_ms, telemetry_ms) / 1000 * 3 + 2),
                'humidity': max(8, max(dht_ms, telemetry_ms) / 1000 * 3 + 2),
                'gas_raw': max(5, max(gas_ms, telemetry_ms) / 1000 * 3 + 2)}

    def publish_software(self, observations):
        with self._lock:
            self._software = deepcopy(observations)

    def set_vision_status(self, status, message):
        if status not in ('starting', 'error', 'unavailable'):
            raise ValueError('Invalid vision lifecycle status')
        with self._lock:
            changed = (status, message) != (self._vision_status, self._vision_message)
            self._vision_status, self._vision_message = status, message
        if changed and status == "error":
            self.notify_history(kind="vision", key="status", value="error", detail=message)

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
            previous_fall = self._vision.get("possible_fall") if self._vision else None
            self._vision = asdict(result)
            self._vision_at = now if captured_at is None else captured_at
            self._vision_status, self._vision_message = 'current', None
        if result.possible_fall is True and previous_fall is not True:
            self.notify_history(kind='vision', key='fall', value='possible fall detected')
        elif result.possible_fall is False and previous_fall is True:
            self.notify_history(kind='vision', key='fall_clear', value='no fall currently detected')

    def snapshot(self):
        with self._lock:
            now = self._clock()
            link_age = None if self._last_event is None else max(0, now - self._last_event)
            if not self._connected:
                link_status = "disconnected"
            elif link_age is None:
                link_status = "waiting"
            else:
                link_status = "current" if link_age <= self._link_ttl else "stale"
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
                    elif key in self._periodic_ttl:
                        status = "current" if age <= self._periodic_ttl[key] else "stale"
                    else:
                        # PIR/relay only emit on change; a heartbeat is not a sample.
                        status = "last_reported"
                sensors[key] = {"value": reading["value"] if reading else None,
                                "status": status, "age_seconds": self._age(age)}
                if key in ('temperature', 'humidity'):
                    offset = self._calibration[key + '_offset']
                    raw = sensors[key]['value']
                    sensors[key]['correction'] = offset
                    sensors[key]['corrected_value'] = None if raw is None else raw + offset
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
                    "transport": dict(self._transport, telemetry_age_seconds=(
                        None if self._telemetry_at is None else self._age(now - self._telemetry_at))),
                    "software_sensors": deepcopy(self._software),
                    "freshness_limits": {**self._periodic_ttl, 'link': self._link_ttl},
                    "calibration": dict(self._calibration),
                    "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "link": {"status": link_status, "age_seconds": self._age(link_age),
                             "message": self._link_message},
                    "serial": {"status": link_status, "age_seconds": self._age(link_age)},
                    "sensors": sensors, "vision": vision}

    @staticmethod
    def _age(value):
        return None if value is None else round(value, 1)
