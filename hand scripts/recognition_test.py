
import subprocess
import time
import sys

import cv2
import numpy as np
import mediapipe as mp

from mediapipe.tasks import python
from mediapipe.tasks.python import vision

# ==========================================
# CONFIGURATION
# ==========================================

MODEL_PATH = "../../Hackathon/2026/models/hands/gesture_recognizer.task"

WIDTH = 640
HEIGHT = 480
FRAMERATE = 15
MAX_HANDS = 2
CONFIDENCE_THRESHOLD = 0.50

# ==========================================
# INITIALIZE MEDIAPIPE
# ==========================================

print("Loading MediaPipe model...", flush=True)

options = vision.GestureRecognizerOptions(
    base_options=python.BaseOptions(
        model_asset_path=MODEL_PATH
    ),
    running_mode=vision.RunningMode.VIDEO,
    num_hands=MAX_HANDS
)

recognizer = vision.GestureRecognizer.create_from_options(options)

print("MediaPipe model loaded!", flush=True)

# ==========================================
# START CAMERA APPLICATION
# ==========================================

command = [
    "rpicam-vid",
    "--timeout", "0",
    "--codec", "mjpeg",
    "--width", str(WIDTH),
    "--height", str(HEIGHT),
    "--framerate", str(FRAMERATE),
    "--output", "-"
]

print("Starting camera and LCD preview...", flush=True)

camera = subprocess.Popen(
    command,
    stdout=subprocess.PIPE,
    stderr=None,
    bufsize=0
)

print("Camera application started!", flush=True)
print("Live preview should appear on the LCD.", flush=True)
print("Show your hand to the camera.", flush=True)
print("Press CTRL+C to stop.", flush=True)
print("------------------------------------", flush=True)

# ==========================================
# JPEG FRAME READER
# ==========================================

buffer = bytearray()
previous_gestures = {}
last_status = time.monotonic()
timestamp_offset = time.monotonic_ns() // 1_000_000

try:

    while True:

        # Read MJPEG data from rpicam-vid
        chunk = camera.stdout.read(4096)

        if not chunk:
            raise RuntimeError(
                "Camera stream ended unexpectedly."
            )

        buffer.extend(chunk)

        # Extract complete JPEG frames
        while True:

            start = buffer.find(b'\xff\xd8')

            if start == -1:
                buffer[:] = buffer[-1:]
                break

            end = buffer.find(b'\xff\xd9', start + 2)

            if end == -1:
                if start > 0:
                    del buffer[:start]
                break

            jpeg_data = bytes(buffer[start:end + 2])
            del buffer[:end + 2]

            # Decode JPEG without displaying or modifying it
            encoded = np.frombuffer(
                jpeg_data,
                dtype=np.uint8
            )

            frame = cv2.imdecode(
                encoded,
                cv2.IMREAD_COLOR
            )

            if frame is None:
                continue

            # Convert BGR to RGB for MediaPipe
            frame_rgb = cv2.cvtColor(
                frame,
                cv2.COLOR_BGR2RGB
            )

            mp_image = mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=frame_rgb
            )

            timestamp = (
                time.monotonic_ns() // 1_000_000
                - timestamp_offset
            )

            result = recognizer.recognize_for_video(
                mp_image,
                timestamp
            )

            # ==================================
            # PROCESS GESTURES
            # ==================================

            current_gestures = {}

            for index, landmarks in enumerate(
                result.hand_landmarks
            ):

                name = "Unclassified"
                confidence = 0.0

                if index < len(result.gestures):

                    categories = result.gestures[index]

                    if categories:

                        name = categories[0].category_name
                        confidence = categories[0].score

                        if confidence < CONFIDENCE_THRESHOLD:
                            name = "Low confidence"

                current_gestures[index] = name

                if previous_gestures.get(index) != name:

                    print(
                        f"Hand {index + 1}: {name} "
                        f"| Confidence: {confidence:.2f}",
                        flush=True
                    )

            if not result.hand_landmarks and previous_gestures:
                print("No hand detected.", flush=True)

            previous_gestures = current_gestures

            # Periodic diagnostic output
            now = time.monotonic()

            if now - last_status >= 3:

                print(
                    f"[STATUS] Hands: "
                    f"{len(result.hand_landmarks)} | "
                    f"Gesture results: {len(result.gestures)}",
                    flush=True
                )

                last_status = now

except KeyboardInterrupt:
    print("\nStopping recognition...", flush=True)

except Exception as error:
    print(f"\nERROR: {error}", flush=True)

finally:

    print("Stopping camera...", flush=True)

    camera.terminate()

    try:
        camera.wait(timeout=5)
    except subprocess.TimeoutExpired:
        camera.kill()
        camera.wait()

    recognizer.close()

    print("Recognition stopped.", flush=True)
