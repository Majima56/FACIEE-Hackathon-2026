"""One headless rpicam-vid capture with bounded JPEG parsing/latest-frame state."""

from dataclasses import dataclass
import os
import subprocess
from threading import Condition, Thread
import time


class JpegParser:
    def __init__(self, limit=2 * 1024 * 1024):
        self.buffer = bytearray()
        self.limit = limit

    def feed(self, chunk):
        self.buffer.extend(chunk)
        latest = None
        while True:
            start = self.buffer.find(b'\xff\xd8')
            if start < 0:
                self.buffer[:] = self.buffer[-1:]
                break
            if start:
                del self.buffer[:start]
            end = self.buffer.find(b'\xff\xd9', 2)
            if end < 0:
                if len(self.buffer) > self.limit:
                    self.buffer[:] = self.buffer[-1:]
                break
            if end + 2 <= self.limit:
                latest = bytes(self.buffer[:end + 2])
            del self.buffer[:end + 2]
        return latest


@dataclass(frozen=True)
class CameraFrame:
    sequence: int
    received_at: float
    jpeg: bytes


class Camera:
    """Drain capture continuously; consumers never queue old inference frames.

    Frame timestamps are receipt times from the camera pipe, not sensor exposure
    timestamps. stdout is a local pipe; no video is saved, previewed or streamed.
    """
    def __init__(self):
        self.condition = Condition()
        self.latest = None
        self.ended = False
        self.process = None
        self.reader = None

    def __enter__(self):
        self.process = subprocess.Popen([
            'rpicam-vid', '--nopreview', '--timeout', '0', '--codec', 'mjpeg',
            '--width', '640', '--height', '480', '--framerate', '10', '--output', '-',
        ], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        self.reader = Thread(target=self._read, name='camera-pipe', daemon=True)
        try:
            self.reader.start()
        except BaseException:
            self.request_stop()
            self.process.wait(timeout=2)
            self.process.stdout.close()
            raise
        return self

    def _read(self):
        parser = JpegParser()
        sequence = 0
        try:
            while chunk := os.read(self.process.stdout.fileno(), 65536):
                jpeg = parser.feed(chunk)
                if jpeg is not None:
                    sequence += 1
                    with self.condition:
                        self.latest = CameraFrame(sequence, time.monotonic(), jpeg)
                        self.condition.notify_all()
        except (OSError, ValueError):
            # Closing the pipe during shutdown also wakes the reader this way.
            pass
        finally:
            with self.condition:
                self.ended = True
                self.condition.notify_all()

    def next_frame(self, after, timeout=.5):
        with self.condition:
            self.condition.wait_for(
                lambda: self.ended or (self.latest and self.latest.sequence > after), timeout)
            if self.latest and self.latest.sequence > after:
                return self.latest
            if self.ended:
                raise RuntimeError('Camera stream ended; check camera access and rpicam-vid')
            return None

    def request_stop(self):
        if self.process is not None:
            try:
                self.process.terminate()
            except ProcessLookupError:
                pass

    def __exit__(self, *args):
        self.request_stop()
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=1)
        self.reader.join(timeout=1)
        self.process.stdout.close()
