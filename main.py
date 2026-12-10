#!/usr/bin/env python3
"""Run the demo with optional IoT/serial acquisition and shared camera inference."""

import argparse
import logging
from pathlib import Path
import re

from ai.worker import VisionWorker
from core.arduino import ArduinoWorker
from core.demo import DemoWorker
from core.history import HistoryStore, default_path
from core.iot import DEFAULT_DEVICE, DEFAULT_SOCKET, IoTWorker
from core.server import serve
from core.state import StateStore
from Interfata.app import create_app
from Interfata.setup import SetupStore


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: loopback)")
    parser.add_argument("--port", type=int, default=5000, help="HTTP port (default: 5000)")
    parser.add_argument("--setup-path", type=Path,
                        default=Path.home() / ".config" / "hearth" / "setup.json",
                        help="First-run operator setup record (default: ~/.config/hearth/setup.json)")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--serial-port", help="Arduino device, e.g. /dev/ttyACM0; opening may reset it")
    source.add_argument("--demo", action="store_true", help="Use explicitly labelled synthetic readings")
    source.add_argument('--iot-device', nargs='?', const=DEFAULT_DEVICE,
                        help=f'Read the installed IoT service (default device: {DEFAULT_DEVICE})')
    parser.add_argument('--iot-socket', default=DEFAULT_SOCKET,
                        help='Local IoT gateway Unix socket path')
    parser.add_argument('--vision', action='store_true',
                        help='Enable live gesture, pose/fall and pose-count inference')
    parser.add_argument('--models-dir', type=Path,
                        default=Path.home() / 'Hackathon' / '2026' / 'models',
                        help='Shared model directory (default: ~/Hackathon/2026/models)')
    parser.add_argument('--gesture-model', type=Path,
                        help='Path to your existing gesture_recognizer.task')
    parser.add_argument('--pose-model', type=Path)
    parser.add_argument('--camera-rotation', type=int, choices=(0, 90, 180, 270),
                        default=0,
                        help='Counterclockwise image rotation in degrees (default: 0)')
    parser.add_argument('--vision-fps', type=float, default=3,
                        help='Maximum inference cycles/second (default: 3; capture is 10 FPS)')
    parser.add_argument('--history-path', type=Path, default=default_path(),
                        help='SQLite event history file (default: XDG state dir)')
    parser.add_argument('--no-history', action='store_true',
                        help='Disable event history recording for this run')
    args = parser.parse_args(argv)
    if args.iot_device is not None and not re.fullmatch(r'[A-Za-z0-9_-]{1,48}', args.iot_device):
        parser.error('--iot-device must be a device ID of 1–48 letters, digits, underscores or hyphens')
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if not .5 <= args.vision_fps <= 10:
        parser.error('--vision-fps must be between 0.5 and 10')
    if args.camera_rotation not in (0, 90, 180, 270):
        parser.error('--camera-rotation must be 0, 90, 180 or 270')
    if args.demo and args.vision:
        parser.error('--demo and --vision cannot be combined')
    args.models_dir = args.models_dir.expanduser()
    args.setup_path = args.setup_path.expanduser()
    args.gesture_model = (args.gesture_model or args.models_dir / 'hands' / 'gesture_recognizer.task').expanduser()
    args.pose_model = (args.pose_model or args.models_dir / 'pose' / 'pose_landmarker_lite.task').expanduser()
    return args


def main():
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    history = None
    observers = ()
    if args.no_history:
        logging.info("Event history is disabled for this run")
    else:
        history = HistoryStore(args.history_path)
        if not args.demo:
            observers = (history.record,)
    state = StateStore(demo=args.demo, source='iot' if args.iot_device else 'serial',
                       observers=observers)
    worker = (DemoWorker(state) if args.demo else
              IoTWorker(state, args.iot_device, socket_path=args.iot_socket) if args.iot_device else
              ArduinoWorker(state, args.serial_port) if args.serial_port else None)
    if worker is None:
        logging.warning("Sensor acquisition is disabled; pass --iot-device for wireless Arduino readings")
    workers = [worker] if worker else []
    if args.vision:
        workers.append(VisionWorker(state, args.gesture_model, args.pose_model,
                                    rotation=args.camera_rotation, fps=args.vision_fps))
    elif not args.demo:
        logging.warning('AI processing is disabled; pass --vision to use the shared model directory')
    # One process, one acquisition worker, one camera, no reloader.
    try:
        serve(create_app(state, setup_store=SetupStore(args.setup_path), history=history),
              host=args.host, port=args.port, workers=workers)
    finally:
        if history is not None:
            history.close()


if __name__ == "__main__":
    main()
