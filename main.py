#!/usr/bin/env python3
"""Run the shared smart-home application, wireless acquisition and optional camera inference."""

import argparse
import logging
from pathlib import Path
import re
import getpass

from core.management import ManagementConfig
from core.iot import DEFAULT_DEVICE, DEFAULT_SOCKET
from core.runtime import build_runtime
from core.server import serve
from core.history import default_path
from Interfata.setup import create_setup_app


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: loopback)")
    parser.add_argument("--port", type=int, default=5000, help="HTTP port (default: 5000)")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--serial-port", help="Arduino device, e.g. /dev/ttyACM0; opening may reset it")
    source.add_argument("--demo", action="store_true", help="Use explicitly labelled synthetic readings")
    source.add_argument('--iot-device', '--device', nargs='?', const=DEFAULT_DEVICE,
                        help=f'Read the installed IoT service (default device: {DEFAULT_DEVICE})')
    parser.add_argument('--iot-socket', '--socket', default=DEFAULT_SOCKET,
                        help='Local IoT gateway Unix socket path')
    management = parser.add_mutually_exclusive_group()
    management.add_argument('--init-management', type=Path, metavar='PRIVATE_CONFIG',
                            help='Create private admin configuration, prompting for a password, then exit')
    management.add_argument('--setup-web', type=Path, metavar='PRIVATE_CONFIG',
                            help='Explicit localhost-only browser bootstrap; exits on Ctrl+C')
    management.add_argument('--management-config', type=Path,
                            help='Enable password-protected management with a private local configuration')
    parser.add_argument('--gas-high', '--threshold', type=int, default=400,
                        help='Experimental raw ADC high threshold; not a calibrated safety limit')
    parser.add_argument('--gas-low', '--safe-threshold', type=int, default=300)
    parser.add_argument('--gas-consecutive', type=int, default=3)
    parser.add_argument('--gas-cooldown', type=float, default=15)
    parser.add_argument('--gas-auto-reset', '--auto-reset', action='store_true')
    parser.add_argument('--arm-delay', type=float, default=30)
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
    parser.add_argument("--history-path", type=Path, default=default_path(), help="Private SQLite event history path")
    parser.add_argument("--no-history", action="store_true", help="Disable event history")
    args = parser.parse_args(argv)
    if args.setup_web and args.host not in ("127.0.0.1", "::1", "localhost"):
        parser.error("--setup-web requires a loopback bind")
    if not 0 <= args.gas_low < args.gas_high <= 1023:
        parser.error('Gas ADC bounds require 0 <= --gas-low < --gas-high <= 1023')
    if not 1 <= args.gas_consecutive <= 20 or not 0 <= args.gas_cooldown <= 600 or not 0 <= args.arm_delay <= 300:
        parser.error('Invalid software sensor count, cooldown or arming delay')
    if args.iot_device is not None and not re.fullmatch(r'[A-Za-z0-9_-]{1,48}', args.iot_device):
        parser.error('--iot-device must be a device ID of 1–48 letters, digits, underscores or hyphens')
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if not .5 <= args.vision_fps <= 10:
        parser.error('--vision-fps must be between 0.5 and 10')
    if args.camera_rotation not in (0, 90, 180, 270):
        parser.error('--camera-rotation must be 0, 90, 180 or 270')
    if args.demo and args.management_config:
        parser.error('--demo cannot use a real management configuration')
    if args.demo and args.vision:
        parser.error('--demo and --vision cannot be combined')
    args.models_dir = args.models_dir.expanduser()
    args.gesture_model = (args.gesture_model or args.models_dir / 'hands' / 'gesture_recognizer.task').expanduser()
    args.pose_model = (args.pose_model or args.models_dir / 'pose' / 'pose_landmarker_lite.task').expanduser()
    return args


def main():
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.init_management:
        password = getpass.getpass('New administrator password (at least 12 characters): ')
        if password != getpass.getpass('Repeat administrator password: '):
            raise SystemExit('Passwords do not match')
        try:
            path = ManagementConfig.initialize(args.init_management, password)
        except (OSError, ValueError) as exc:
            raise SystemExit(str(exc)) from None
        logging.info('Administrator configuration created at %s; browser username is admin', path)
        return
    if args.setup_web:
        import secrets
        token = secrets.token_urlsafe(24)
        print("One-time setup code (enter in the local browser):", token, flush=True)
        serve(create_setup_app(args.setup_web, token), host=args.host, port=args.port)
        return
    runtime = build_runtime(args)
    if not runtime.workers:
        logging.warning('No sensor source configured; open System for setup status')
    try:
        serve(runtime.app, host=args.host, port=args.port, workers=runtime.workers)
    finally:
        runtime.close()


if __name__ == "__main__":
    main()
