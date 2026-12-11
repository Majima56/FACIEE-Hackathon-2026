"""One application composition root; construction never starts workers."""
from dataclasses import dataclass
import logging
import sqlite3
from core.history import HistoryStore
from core.notifications import Notifier

from ai.feed import LiveFeed
from ai.worker import VisionWorker
from core.arduino import ArduinoWorker
from core.demo import DemoWorker
from actions.outputs import OutputController
from core.iot import IoTWorker
from core.management import Management, ManagementConfig
from core.state import StateStore
from core.home import HomeEngine
from Interfata.app import create_app


@dataclass
class ApplicationRuntime:
    state: StateStore
    management: object
    app: object
    workers: tuple
    home: HomeEngine
    history: object = None

    def close(self):
        if self.history is not None:
            self.history.close()


def build_runtime(args):
    source = 'iot' if args.iot_device else 'serial' if args.serial_port else 'disabled'
    history = None
    if not args.no_history and not args.demo:
        try:
            history = HistoryStore(args.history_path)
        except (OSError, sqlite3.Error, ValueError):
            logging.exception("History unavailable; continuing without recording")
    state = StateStore(demo=args.demo, source=source,
                       observers=(history.record_live,) if history else ())
    manager = (Management(state, ManagementConfig.load(args.management_config))
               if args.management_config else None)
    # Outbound contacts exist only with a private caretaker configuration (never in demo).
    notifier = (Notifier(manager.notification_settings, observer=state.notify_history)
                if manager else None)
    # Door/light outputs exist only with a caretaker configuration and the IoT gateway;
    # every output is off until the caretaker adds it in Manage > Doors and lights.
    outputs = (OutputController(manager.output_settings(args.iot_device))
               if manager and args.iot_device else None)
    home = HomeEngine(state, gas_high=args.gas_high, gas_low=args.gas_low,
                      consecutive=args.gas_consecutive, cooldown=args.gas_cooldown,
                      manual_reset=not args.gas_auto_reset, arm_delay=args.arm_delay,
                      saved_state=manager.load_home_state() if manager else None,
                      persist=manager.save_home_state if manager else None,
                      automation=manager.automation_settings() if manager else None,
                      notifier=notifier, outputs=outputs,
                      care=manager.care_settings() if manager else None)
    if manager:
        manager.home = home
        manager.notifier = notifier
        manager.outputs = outputs
    workers = [notifier] if notifier else []
    if args.demo:
        workers.append(DemoWorker(state, home=home))
    elif args.iot_device:
        workers.append(IoTWorker(state, args.iot_device, socket_path=args.iot_socket, management=manager, home=home,
                                 outputs=outputs))
    elif args.serial_port:
        workers.append(ArduinoWorker(state, args.serial_port, home=home))
    # The caretaker live view exists only with live vision and a caretaker account.
    feed = LiveFeed() if args.vision and manager is not None else None
    if args.vision:
        workers.append(VisionWorker(state, args.gesture_model, args.pose_model,
                                    rotation=args.camera_rotation, fps=args.vision_fps, home=home,
                                    feed=feed, face_model=args.face_model))
    app = create_app(state, management=manager, history=history, allow_lan_http=args.lan_http, feed=feed)
    return ApplicationRuntime(state, manager, app, tuple(workers), home, history)
