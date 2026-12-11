"""Caretaker live view: the last few analysed frames, in memory only.

The vision worker offers each processed frame together with the detection
geometry computed on it. Frames are kept only while a caretaker has the video
page open (a request within DEMAND_SECONDS); otherwise nothing is kept and the
worker does no extra work. At most KEEP frames exist, none is written to disk,
history or logs, and frames older than MAX_AGE are never served.

Coordinates in `overlay` are normalised to the served image (0..1, origin top
left), so the browser can draw markers at any display size:

    {'hands': [{'label', 'confidence', 'box': [x0, y0, x1, y1], 'points': [[x, y], ...]}],
     'people': [{'box': [...], 'points': [[x, y] or None, ...], 'fall': True | False | None}],
     'fall': True | False | None}       # the frame-wide fall indication
"""

from collections import deque
from dataclasses import dataclass
from threading import Lock
import time

DEMAND_SECONDS = 10
KEEP = 3
MAX_AGE = 30
MAX_JPEG = 2 * 1024 * 1024


@dataclass(frozen=True)
class LiveFrame:
    sequence: int
    captured_at: float
    jpeg: bytes
    overlay: dict


class LiveFeed:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._lock = Lock()
        self._frames = deque(maxlen=KEEP)
        self._requested_at = None

    def request(self):
        """A caretaker is watching: keep publishing for the next DEMAND_SECONDS."""
        with self._lock:
            self._requested_at = self.clock()

    def wanted(self):
        with self._lock:
            return self._wanted()

    def _wanted(self):
        watching = (self._requested_at is not None
                    and self.clock() - self._requested_at <= DEMAND_SECONDS)
        if not watching:
            self._frames.clear()
        return watching

    def publish(self, sequence, captured_at, jpeg, overlay):
        if (not isinstance(jpeg, (bytes, bytearray)) or not 4 <= len(jpeg) <= MAX_JPEG
                or not jpeg.startswith(b'\xff\xd8')):
            return False
        with self._lock:
            if not self._wanted():
                return False
            self._frames.append(LiveFrame(int(sequence), float(captured_at), bytes(jpeg),
                                          overlay if isinstance(overlay, dict) else {}))
            return True

    def latest(self):
        with self._lock:
            if not self._wanted() or not self._frames:
                return None
            frame = self._frames[-1]
            return frame if self.clock() - frame.captured_at <= MAX_AGE else None

    def frame(self, sequence):
        with self._lock:
            if not self._wanted():
                return None
            now = self.clock()
            return next((f for f in self._frames
                         if f.sequence == sequence and now - f.captured_at <= MAX_AGE), None)

    def age(self, frame):
        return max(0.0, self.clock() - frame.captured_at)

    def clear(self):
        with self._lock:
            self._frames.clear()
