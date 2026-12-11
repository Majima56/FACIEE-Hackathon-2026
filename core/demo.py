"""Opt-in synthetic events for UI development; never opens serial or a camera."""

import math
from threading import Event, Thread

from core.vision import HandSignal, VisionResult


class DemoWorker(Thread):
    def __init__(self, state, *, home=None):
        super().__init__(name="demo-producer", daemon=True)
        self.state = state
        self.home = home
        self._stopping = Event()

    def stop(self):
        self._stopping.set()

    def run(self):
        self.state.set_connected(True)
        tick = 0
        try:
            while not self._stopping.is_set():
                phase = (tick // 8) % 4
                for kind, fields in (
                    ("dht", {"temp": round(23 + math.sin(tick / 15) * 0.6, 1), "hum": 46}),
                    ("gas", {"raw": 180 + tick % 15}),
                    ("pir", {"motion": int(phase != 0)}),
                    ("relay", {"on": 0}),
                ):
                    event = {"type": kind, "ts": tick * 1000, **fields}
                    self.state.on_sensor_event(event)
                    if self.home:
                        self.home.consume(event, 0)
                result = VisionResult(
                    source="Synthetic demo",
                    hand_signals=(HandSignal("Open palm", 0.94),) if phase == 1 else (),
                    possible_fall=phase == 3,
                    people_count=(0, 1, 2, 1)[phase],
                )
                self.state.publish_vision(result)
                if self.home:
                    self.home.consume_vision(result)
                tick += 1
                if self.home:
                    self.home.tick()
                self._stopping.wait(1)
        finally:
            self.state.set_connected(False)
