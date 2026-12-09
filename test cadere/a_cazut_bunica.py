#!/usr/bin/env python3
"""
Elderly fall-detection prototype — single-file Raspberry Pi CSI version.

Requirements:
  - Raspberry Pi OS with Picamera2 installed from apt
  - OpenCV and NumPy installed from apt
  - A MediaPipe Tasks runtime that supports mp.tasks on this OS/CPU
  - pose_landmarker_lite.task beside this script (or set MODEL_PATH)

IMPORTANT:
This is an experimental assistive-monitoring prototype, NOT a medical device.
It can miss falls and produce false alarms. Do not rely on it as the sole
means of requesting or providing emergency assistance.
"""

from __future__ import annotations

import csv
import logging
import math
import os
import signal
import sys
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

# --------------------------- USER CONFIGURATION ---------------------------

SCRIPT_DIR = Path(__file__).resolve().parent
MODEL_PATH = Path(os.getenv(
    "MODEL_PATH", str(SCRIPT_DIR / "pose_landmarker_lite.task")
))
LOG_PATH = Path(os.getenv(
    "EVENT_LOG", str(SCRIPT_DIR / "fall_events.csv")
))

CAMERA_WIDTH = int(os.getenv("CAMERA_WIDTH", "640"))
CAMERA_HEIGHT = int(os.getenv("CAMERA_HEIGHT", "480"))
CAMERA_FPS = int(os.getenv("CAMERA_FPS", "20"))

# Landmark confidence threshold.
MIN_LANDMARK_VISIBILITY = 0.45

# Experimental image-plane thresholds; calibrate for the installed camera.
TORSO_NEAR_HORIZONTAL_DEG = 55.0
TORSO_UPRIGHT_DEG = 30.0
RAPID_DOWNWARD_HIP_SHIFT = 0.10   # fraction of image height
RAPID_SHIFT_WINDOW_SEC = 0.9
HORIZONTAL_CONFIRM_SEC = 1.5
CANDIDATE_VALID_SEC = 3.0
UPRIGHT_RESET_SEC = 2.0

# Print periodic status to the terminal.
STATUS_INTERVAL_SEC = 2.0

# Set to True to display a local preview window (requires a graphical desktop).
SHOW_PREVIEW = False

# ------------------------------ LOGGING -----------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("elderly-fall-detection")

# --------------------------- POSE PROCESSING ------------------------------

LEFT_SHOULDER = 11
RIGHT_SHOULDER = 12
LEFT_HIP = 23
RIGHT_HIP = 24


@dataclass
class PoseFeatures:
    hip_y: float
    torso_angle_deg: float
    visibility: float


def extract_pose_features(landmarks) -> PoseFeatures | None:
    """Extract simple 2D torso features from MediaPipe's 33 landmarks."""
    points = [
        landmarks[LEFT_SHOULDER],
        landmarks[RIGHT_SHOULDER],
        landmarks[LEFT_HIP],
        landmarks[RIGHT_HIP],
    ]

    visibility = [
        float(getattr(point, "visibility", 0.0))
        for point in points
    ]
    if min(visibility) < MIN_LANDMARK_VISIBILITY:
        return None

    shoulder_x = (points[0].x + points[1].x) / 2.0
    shoulder_y = (points[0].y + points[1].y) / 2.0
    hip_x = (points[2].x + points[3].x) / 2.0
    hip_y = (points[2].y + points[3].y) / 2.0

    dx = shoulder_x - hip_x
    dy = shoulder_y - hip_y

    # 0 degrees is approximately upright; 90 degrees is approximately
    # horizontal in the camera image. This is not a 3D body angle.
    angle = math.degrees(math.atan2(abs(dx), abs(dy) + 1e-6))

    return PoseFeatures(
        hip_y=hip_y,
        torso_angle_deg=angle,
        visibility=sum(visibility) / len(visibility),
    )


# ------------------------- FALL RULE ENGINE -------------------------------

class RuleFallDetector:
    """
    Prototype temporal rule:
      1. Detect a rapid downward shift in hip image position.
      2. Require the torso to appear near-horizontal.
      3. Require the horizontal posture to persist briefly.
      4. Latch the alert until a sustained upright posture is observed.

    This heuristic is camera-dependent and is not a validated fall detector.
    """

    def __init__(self):
        self.history = deque()
        self.candidate_until = 0.0
        self.horizontal_since = None
        self.upright_since = None
        self.alert_latched = False

    def update(self, now: float, features: PoseFeatures | None):
        if features is None:
            # Missing landmarks are unknown, not evidence of a fall or safety.
            return "POSE_UNAVAILABLE", False

        self.history.append((now, features.hip_y))
        while self.history and now - self.history[0][0] > 2.0:
            self.history.popleft()

        old_sample = None
        for sample_time, sample_y in self.history:
            age = now - sample_time
            if 0.5 <= age <= RAPID_SHIFT_WINDOW_SEC:
                old_sample = (sample_time, sample_y)
                break

        downward_shift = (
            features.hip_y - old_sample[1]
            if old_sample is not None else 0.0
        )
        rapid_downward_change = (
            old_sample is not None
            and downward_shift >= RAPID_DOWNWARD_HIP_SHIFT
        )

        horizontal = (
            features.torso_angle_deg >= TORSO_NEAR_HORIZONTAL_DEG
        )
        upright = features.torso_angle_deg <= TORSO_UPRIGHT_DEG

        if (
            rapid_downward_change
            and horizontal
            and not self.alert_latched
        ):
            self.candidate_until = now + CANDIDATE_VALID_SEC

        candidate_active = now <= self.candidate_until

        if candidate_active and horizontal and not self.alert_latched:
            if self.horizontal_since is None:
                self.horizontal_since = now
            elif now - self.horizontal_since >= HORIZONTAL_CONFIRM_SEC:
                self.alert_latched = True
                self.upright_since = None
                return "POSSIBLE_FALL_ALERT", True
        else:
            self.horizontal_since = None

        if self.alert_latched:
            if upright:
                if self.upright_since is None:
                    self.upright_since = now
                elif now - self.upright_since >= UPRIGHT_RESET_SEC:
                    self.alert_latched = False
                    self.candidate_until = 0.0
                    self.horizontal_since = None
                    self.upright_since = None
                    return "REARMED_UPRIGHT", False
            else:
                self.upright_since = None
            return "ALERT_LATCHED", False

        if candidate_active:
            return "POSSIBLE_FALL_CANDIDATE", False
        if horizontal:
            return "HORIZONTAL_POSTURE", False
        if upright:
            return "UPRIGHT", False
        return "MOVING_OR_OTHER_POSTURE", False


# --------------------------- EVENT LOGGING --------------------------------

def initialize_event_log():
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not LOG_PATH.exists():
        with LOG_PATH.open("w", newline="", encoding="utf-8") as file:
            csv.writer(file).writerow(
                ["timestamp_utc", "event", "details"]
            )


def record_event(event: str, details: str = ""):
    timestamp = datetime.now(timezone.utc).isoformat()
    with LOG_PATH.open("a", newline="", encoding="utf-8") as file:
        csv.writer(file).writerow([timestamp, event, details])
    log.warning("%s | %s", event, details)


# --------------------------- MAIN APPLICATION -----------------------------

def check_dependencies():
    if not MODEL_PATH.is_file():
        raise FileNotFoundError(
            f"Model file not found: {MODEL_PATH}\n"
            "Put pose_landmarker_lite.task in the same folder as this script, "
            "or set the MODEL_PATH environment variable."
        )

    try:
        from picamera2 import Picamera2  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "Picamera2 is missing. Install it with:\n"
            "sudo apt install python3-picamera2"
        ) from exc

    try:
        import cv2  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "OpenCV is missing. Install it with:\n"
            "sudo apt install python3-opencv"
        ) from exc

    try:
        import mediapipe as mp
        if not hasattr(mp, "tasks"):
            raise ImportError("mediapipe.tasks API is unavailable")
        return mp
    except Exception as exc:
        raise RuntimeError(
            "A working MediaPipe Tasks runtime is not available in this "
            "Python environment.\n\n"
            "Compatibility note: Google's current prebuilt ARM64 MediaPipe "
            "Tasks guidance targets Raspberry Pi 5 or newer, not Raspberry "
            "Pi 4. Picamera2 capture can work on the Pi 4, but this script's "
            "pose-inference stage may not. Use a validated Pi 4-compatible "
            "MediaPipe Tasks build or run inference on a supported separate "
            "computer. Do not assume an unofficial legacy package supports "
            "the .task model and mp.tasks API."
        ) from exc


def main():
    mp = check_dependencies()

    import cv2
    from picamera2 import Picamera2

    initialize_event_log()

    camera = Picamera2()
    camera_config = camera.create_video_configuration(
        main={
            "size": (CAMERA_WIDTH, CAMERA_HEIGHT),
            "format": "RGB888",
        },
        controls={"FrameRate": CAMERA_FPS},
    )
    camera.configure(camera_config)

    BaseOptions = mp.tasks.BaseOptions
    RunningMode = mp.tasks.vision.RunningMode
    PoseLandmarker = mp.tasks.vision.PoseLandmarker
    PoseLandmarkerOptions = mp.tasks.vision.PoseLandmarkerOptions

    options = PoseLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL_PATH)),
        running_mode=RunningMode.VIDEO,
        num_poses=1,
        min_pose_detection_confidence=0.5,
        min_pose_presence_confidence=0.5,
        min_tracking_confidence=0.5,
    )

    detector = RuleFallDetector()
    last_timestamp_ms = -1
    last_status_log = 0.0
    running = True

    def request_stop(_signal_number, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)

    log.info("Starting Raspberry Pi CSI camera...")
    camera.start()
    time.sleep(2.0)  # allow auto-exposure and white balance to settle

    log.info("Fall detection started. Press Ctrl+C to stop.")
    log.info("Camera: CSI via Picamera2; resolution: %sx%s",
             CAMERA_WIDTH, CAMERA_HEIGHT)

    try:
        with PoseLandmarker.create_from_options(options) as landmarker:
            while running:
                try:
                    # Picamera2 RGB888 is delivered in OpenCV-compatible
                    # channel order on this configuration; convert below
                    # to RGB for MediaPipe.
                    frame = camera.capture_array()
                except Exception:
                    log.exception("Camera frame capture failed.")
                    time.sleep(0.5)
                    continue

                # Correct the camera's physical 90-degree left rotation.
                frame = cv2.rotate(frame, cv2.ROTATE_90_COUNTERCLOCKWISE)

                # Resize using swapped dimensions to preserve the rotated aspect ratio.
                frame = cv2.resize(
                    frame,
                    (CAMERA_HEIGHT, CAMERA_WIDTH),
                    interpolation=cv2.INTER_AREA,
                )

                # Convert to RGB for MediaPipe.
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

                timestamp_ms = int(time.monotonic() * 1000)
                timestamp_ms = max(timestamp_ms, last_timestamp_ms + 1)
                last_timestamp_ms = timestamp_ms

                mp_image = mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=rgb,
                )
                result = landmarker.detect_for_video(
                    mp_image, timestamp_ms
                )

                if result.pose_landmarks:
                    features = extract_pose_features(
                        result.pose_landmarks[0]
                    )
                else:
                    features = None

                now = time.monotonic()
                status, alert = detector.update(now, features)

                if alert:
                    details = (
                        f"status={status}; "
                        f"torso_angle={features.torso_angle_deg:.1f}; "
                        f"hip_y={features.hip_y:.3f}"
                    )
                    record_event("POSSIBLE_FALL", details)
                    print(
                        "\n*** POSSIBLE FALL DETECTED — "
                        "PLEASE CHECK THE PERSON ***\n",
                        flush=True,
                    )
                    # Terminal bell; this is not a remote caregiver alert.
                    print("\a", end="", flush=True)

                if now - last_status_log >= STATUS_INTERVAL_SEC:
                    if features is None:
                        log.info("status=%s", status)
                    else:
                        log.info(
                            "status=%s torso=%.1fdeg hip_y=%.3f visibility=%.2f",
                            status,
                            features.torso_angle_deg,
                            features.hip_y,
                            features.visibility,
                        )
                    last_status_log = now

                if SHOW_PREVIEW:
                    cv2.imshow("Fall detection preview", frame)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        running = False

    finally:
        camera.stop()
        if SHOW_PREVIEW:
            cv2.destroyAllWindows()
        log.info("Fall detection stopped.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        log.error("%s", error)
        sys.exit(1)
