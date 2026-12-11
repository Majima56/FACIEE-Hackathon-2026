"""Background live vision orchestration, independent of HTTP requests."""

import logging
from threading import Event, Thread
import time

from ai.camera import Camera
from ai.inference import Inference
from ai.motion import RhythmSampler


class VisionWorker(Thread):
    def __init__(self, state, gesture_model, pose_model, *, rotation=0, fps=3,
                 camera_factory=Camera, inference_factory=Inference, home=None, feed=None, face_model=None):
        super().__init__(name='vision-worker', daemon=True)
        self.state, self.gesture_model, self.pose_model = state, gesture_model, pose_model
        self.rotation, self.fps = rotation, fps
        self.camera_factory, self.inference_factory = camera_factory, inference_factory
        self.home = home
        self.feed = feed
        self.face_model = face_model
        self._sampler = None
        self._stopping = Event()
        self._camera = None

    def stop(self):
        self._stopping.set()
        if self._camera is not None:
            self._camera.request_stop()

    def _care(self, inference):
        signals = getattr(inference, 'signals', None)
        if signals is None or not hasattr(signals, 'people'):
            return
        if self._sampler is not None:
            # Follow the largest person for the rhythmic-motion window.
            people = sorted(signals.people, key=lambda p: (p.box[2] - p.box[0]) * (p.box[3] - p.box[1]))
            self._sampler.rhythm.set_box(people[-1].box if people else None)
        rhythm = None
        if self._sampler is not None:
            self.home.vision_capabilities['rhythm'] = self._sampler.is_alive()
            rhythm = self._sampler.analyse(signals.at)
        self.home.consume_care(signals, rhythm)

    def _offer(self, inference, frame):
        """Hand the analysed frame to the caretaker view, only while someone watches."""
        if self.feed is None or not self.feed.wanted():
            return
        encode = getattr(inference, 'frame_jpeg', None)
        overlay = getattr(inference, 'overlay', None)
        if callable(encode) and isinstance(overlay, dict):
            jpeg = encode(frame)
            if jpeg:
                self.feed.publish(frame.sequence, frame.received_at, jpeg, overlay)

    def run(self):
        self.state.set_vision_status('starting', 'Loading AI models and camera')
        try:
            extra = {}
            if self.face_model is not None and self.home is not None:
                extra = {'face_model': self.face_model, 'wants': self.home.care_needs}
            with self.inference_factory(self.gesture_model, self.pose_model, rotation=self.rotation, **extra) as inference:
                if self.home is not None:
                    self.home.vision_capabilities = {'face': getattr(inference, 'faces', None) is not None,
                                                     'rhythm': True}
                if self._stopping.is_set():
                    return
                with self.camera_factory() as camera:
                    self._camera = camera
                    if self.home is not None:
                        # Every camera frame (not just analysed ones) for the seizure rule, only when enabled.
                        self._sampler = RhythmSampler(camera, self.rotation,
                                                      enabled=lambda: self.home.care_needs()['rhythm'])
                        self._sampler.start()
                    sequence, last_received = 0, time.monotonic()
                    while not self._stopping.is_set():
                        frame = camera.next_frame(sequence)
                        if frame is None:
                            if time.monotonic() - last_received > 5:
                                raise RuntimeError('Camera delivered no frames for five seconds')
                            continue
                        sequence, last_received = frame.sequence, frame.received_at
                        if time.monotonic() - frame.received_at > 2:
                            continue
                        result = inference.process(frame)
                        # Discard delayed results; never refresh stale frames as current.
                        if not self._stopping.is_set():
                            self.state.publish_vision(result, captured_at=frame.received_at)
                            if self.home is not None:
                                self.home.consume_vision(result)
                                self._care(inference)
                            self._offer(inference, frame)
                        self._stopping.wait(1 / self.fps)
        except Exception:
            if not self._stopping.is_set():
                logging.exception('Live vision failed; check model paths, runtime and camera access')
                self.state.set_vision_status('error', 'AI processing failed; check application log')
        finally:
            self._camera = None
            if self._sampler is not None:
                self._sampler.stop()
                self._sampler = None
            if self.home is not None:
                self.home.vision_capabilities = {'face': False, 'rhythm': False}
            if self.feed is not None:
                self.feed.clear()
            if self._stopping.is_set():
                self.state.set_vision_status('unavailable', 'AI processing stopped')
