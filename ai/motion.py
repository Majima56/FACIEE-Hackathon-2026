"""Rhythmic-motion measure for the experimental seizure rule.

Pose inference runs at about 3 frames per second, too slow to see convulsive
jerks (typically 1–4 Hz). This sampler instead uses every camera frame (about
10 per second, Nyquist 5 Hz): it decodes a quarter-size greyscale image (cheap
JPEG DCT downscaling), measures pixel change inside the last known person box,
and looks for a dominant rhythm over a 10 s window (see BAND).
Runs only while the seizure detector is enabled; nothing is stored.
"""
from collections import deque
import logging
from threading import Event, Lock, Thread

WINDOW = 10.0
MIN_SAMPLES = 40
# Frame-difference energy peaks twice per movement cycle (out and back), so a jerk
# rhythm of f Hz shows at 2f. With the 10 fps camera (Nyquist 5 Hz) this band covers
# jerks of about 0.8-2.5 Hz; faster ones alias into it and are still flagged.
BAND = (1.6, 5.0)


class MotionRhythm:
    def __init__(self):
        self.samples = deque(maxlen=256)
        self.lock = Lock()   # sampler thread appends, vision thread analyses
        self.box = None
        self._previous = None

    def set_box(self, box):
        self.box = box

    def feed(self, image, at, np):
        """image: 2-D uint8 array; np: numpy module (imported by the caller)."""
        if self.box is None:
            self._previous = None
            return
        height, width = image.shape
        x0, y0, x1, y1 = self.box
        margin = .05
        crop = image[max(0, int((y0 - margin) * height)):min(height, int((y1 + margin) * height) + 1),
                     max(0, int((x0 - margin) * width)):min(width, int((x1 + margin) * width) + 1)]
        if crop.size < 64:
            self._previous = None
            return
        if self._previous is not None and self._previous.shape == crop.shape:
            energy = float(np.mean(np.abs(crop.astype(np.int16) - self._previous.astype(np.int16))))
            with self.lock:
                self.samples.append((at, energy))
        self._previous = crop.copy()

    def analyse(self, now, np):
        with self.lock:
            recent = [(t, e) for t, e in self.samples if now - t <= WINDOW]
        if len(recent) < MIN_SAMPLES or recent[-1][0] - recent[0][0] < .6 * WINDOW:
            return None
        times = np.array([t for t, _ in recent])
        values = np.array([e for _, e in recent])
        step = (times[-1] - times[0]) / (len(times) - 1)
        if step <= 0:
            return None
        uniform = np.interp(np.arange(times[0], times[-1], step), times, values)
        centred = uniform - uniform.mean()
        power = np.abs(np.fft.rfft(centred)) ** 2
        freqs = np.fft.rfftfreq(len(centred), step)
        usable = (freqs >= .3)
        band = (freqs >= BAND[0]) & (freqs <= BAND[1])
        total = float(power[usable].sum())
        if total <= 0 or not band.any():
            return None
        peak = int(np.argmax(np.where(band, power, 0)))
        return {'hz': round(float(freqs[peak]) / 2, 2), 'ratio': round(float(power[band].sum()) / total, 3),
                'energy': round(float(values.mean()), 2)}


class RhythmSampler(Thread):
    """Reads every camera frame while `enabled()` is true. Imports cv2/numpy lazily."""

    def __init__(self, camera, rotation=0, enabled=lambda: False):
        super().__init__(name='motion-rhythm', daemon=True)
        self.camera, self.rotation, self.enabled = camera, rotation, enabled
        self.rhythm = MotionRhythm()
        self._stopping = Event()
        self.np = None

    def stop(self):
        self._stopping.set()

    def analyse(self, now):
        return self.rhythm.analyse(now, self.np) if self.np is not None else None

    def run(self):
        sequence = 0
        cv2 = np = rotations = None
        try:
            while not self._stopping.is_set():
                if not self.enabled():
                    with self.rhythm.lock:
                        self.rhythm.samples.clear()
                    self._stopping.wait(1)
                    continue
                if cv2 is None:
                    # Imported on first use so a disabled rule costs nothing.
                    import cv2
                    import numpy as np
                    rotations = {90: cv2.ROTATE_90_COUNTERCLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_CLOCKWISE}
                    self.np = np
                frame = self.camera.next_frame(sequence, timeout=.5)
                if frame is None:
                    continue
                sequence = frame.sequence
                image = cv2.imdecode(np.frombuffer(frame.jpeg, dtype=np.uint8), cv2.IMREAD_REDUCED_GRAYSCALE_4)
                if image is None:
                    continue
                if self.rotation:
                    image = cv2.rotate(image, rotations[self.rotation])
                self.rhythm.feed(image, frame.received_at, np)
        except RuntimeError:
            pass   # camera ended; the vision worker reports it
        except Exception:
            logging.exception('Rhythmic-motion sampler stopped')
