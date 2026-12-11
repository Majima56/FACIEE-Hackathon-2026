"""MediaPipe Tasks adapter using the same decoded RGB frame for both models."""

from contextlib import ExitStack
import math
from pathlib import Path

from ai.behaviour import BehaviourAnalyzer
from ai.falls import FallTracker
from core.vision import HandSignal, VisionResult

MIN_VISIBILITY = .5
FACE_INTERVAL = 1.0      # seconds between face-landmark runs (FAST only; ~1 fps is enough)


def _point(landmark, visibility=False):
    """Normalised (x, y) rounded for transport, or None when unusable."""
    try:
        x, y = float(landmark.x), float(landmark.y)
        seen = float(getattr(landmark, 'visibility', 1.0)) if visibility else 1.0
    except (AttributeError, TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (x, y, seen)) or seen < MIN_VISIBILITY:
        return None
    return [round(min(max(x, -.1), 1.1), 4), round(min(max(y, -.1), 1.1), 4)]


def _points(landmarks, visibility=False):
    try:
        return [_point(landmark, visibility) for landmark in list(landmarks)[:33]]
    except TypeError:
        return []


def _box(points):
    present = [p for p in points if p is not None]
    if not present:
        return None
    xs, ys = [p[0] for p in present], [p[1] for p in present]
    return [min(xs), min(ys), max(xs), max(ys)]


class Inference:
    def __init__(self, gesture_model, pose_model, *, rotation=0, max_people=4, face_model=None, wants=None):
        if gesture_model is None:
            raise ValueError('Set --gesture-model to the existing .task file')
        self.gesture_model, self.pose_model = Path(gesture_model), Path(pose_model)
        self.rotation, self.max_people = rotation, max_people
        self.stack = ExitStack()
        self.last_timestamp = -1
        self.falls = FallTracker(max_people)
        self.overlay, self._shown = None, None
        # Optional FAST face model: loaded only if the file exists, run only when wanted().
        self.face_model = Path(face_model) if face_model else None
        self.wants = wants or (lambda: {})
        self.faces = None
        self._face_at = None
        self.behaviour = BehaviourAnalyzer()
        self.signals = None

    def __enter__(self):
        for label, path in (('gesture', self.gesture_model), ('pose', self.pose_model)):
            if not path.is_file():
                raise FileNotFoundError(f'{label} model missing: {path}')
        import cv2
        import numpy as np
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python import vision

        self.cv, self.np, self.mp = cv2, np, mp
        try:
            self.gestures = self.stack.enter_context(vision.GestureRecognizer.create_from_options(
                vision.GestureRecognizerOptions(
                    base_options=BaseOptions(model_asset_path=str(self.gesture_model)),
                    running_mode=vision.RunningMode.VIDEO, num_hands=2)))
            self.poses = self.stack.enter_context(vision.PoseLandmarker.create_from_options(
                vision.PoseLandmarkerOptions(
                    base_options=BaseOptions(model_asset_path=str(self.pose_model)),
                    running_mode=vision.RunningMode.VIDEO, num_poses=self.max_people,
                    min_pose_detection_confidence=.5, min_pose_presence_confidence=.5,
                    min_tracking_confidence=.5)))
            if self.face_model is not None and self.face_model.is_file():
                self.faces = self.stack.enter_context(vision.FaceLandmarker.create_from_options(
                    vision.FaceLandmarkerOptions(
                        base_options=BaseOptions(model_asset_path=str(self.face_model)),
                        running_mode=vision.RunningMode.VIDEO, num_faces=1)))
        except Exception:
            self.stack.close()
            raise
        return self

    def process(self, frame):
        cv = self.cv
        bgr = cv.imdecode(self.np.frombuffer(frame.jpeg, dtype=self.np.uint8), cv.IMREAD_COLOR)
        if bgr is None:
            raise ValueError('Camera returned an undecodable JPEG')
        rotations = {90: cv.ROTATE_90_COUNTERCLOCKWISE, 180: cv.ROTATE_180,
                     270: cv.ROTATE_90_CLOCKWISE}
        if self.rotation:
            bgr = cv.rotate(bgr, rotations[self.rotation])
        image = self.mp.Image(image_format=self.mp.ImageFormat.SRGB,
                              data=cv.cvtColor(bgr, cv.COLOR_BGR2RGB))
        timestamp = max(int(frame.received_at * 1000), self.last_timestamp + 1)
        self.last_timestamp = timestamp
        gesture_result = self.gestures.recognize_for_video(image, timestamp)
        pose_result = self.poses.detect_for_video(image, timestamp)
        hands, hand_marks = [], []
        for index, landmarks in enumerate(gesture_result.hand_landmarks):
            categories = gesture_result.gestures[index] if index < len(gesture_result.gestures) else []
            best = categories[0] if categories else None
            label, confidence = ('Unclassified', 0.0) if best is None else (best.category_name, float(best.score))
            if not label or label == 'None' or confidence < .5:
                label = 'Unclassified'
            signal = HandSignal(label.replace('_', ' '), confidence)
            hands.append(signal)
            points = _points(landmarks)
            hand_marks.append({'label': signal.label, 'confidence': round(signal.confidence, 3),
                               'box': _box(points), 'points': points})
        poses = pose_result.pose_landmarks
        fall = self.falls.update(frame.received_at, poses)
        people = []
        for index, landmarks in enumerate(poses):
            points = _points(landmarks, visibility=True)
            flags = self.falls.pose_flags
            people.append({'box': _box(points), 'points': points,
                           'fall': flags[index] if index < len(flags) else None})
        face = None
        if (self.faces is not None and self.wants().get('face')
                and (self._face_at is None or frame.received_at - self._face_at >= FACE_INTERVAL)):
            self._face_at = frame.received_at
            faces = self.faces.detect_for_video(image, timestamp).face_landmarks
            face = faces[0] if faces else None
        self.signals = self.behaviour.update(frame.received_at, poses, face)
        # Geometry for the caretaker live view (ai/feed.py); never stored or logged.
        self.overlay = {'hands': hand_marks, 'people': people, 'fall': fall}
        self._shown = bgr
        return VisionResult(
            source=f'MediaPipe · up to {self.max_people} pose detections',
            hand_signals=tuple(hands), people_count=len(poses), possible_fall=fall)

    def frame_jpeg(self, frame):
        """The image the overlay belongs to: the camera JPEG, re-encoded only if rotated."""
        if not self.rotation:
            return frame.jpeg
        ok, encoded = self.cv.imencode('.jpg', self._shown, [self.cv.IMWRITE_JPEG_QUALITY, 80])
        return encoded.tobytes() if ok else None

    def __exit__(self, *args):
        self.stack.close()
