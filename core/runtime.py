"""One application composition root; construction never starts workers."""
from dataclasses import dataclass

from ai.worker import VisionWorker
from core.arduino import ArduinoWorker
from core.demo import DemoWorker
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


def build_runtime(args):
    source = 'iot' if args.iot_device else 'serial' if args.serial_port else 'disabled'
    state = StateStore(demo=args.demo, source=source)
    manager = (Management(state, ManagementConfig.load(args.management_config))
               if args.management_config else None)
    home = HomeEngine(state, gas_high=args.gas_high, gas_low=args.gas_low,
                      consecutive=args.gas_consecutive, cooldown=args.gas_cooldown,
                      manual_reset=not args.gas_auto_reset, arm_delay=args.arm_delay,
                      saved_state=manager.load_home_state() if manager else None,
                      persist=manager.save_home_state if manager else None)
    if manager:
        manager.home = home
    workers = []
    if args.demo:
        workers.append(DemoWorker(state, home=home))
    elif args.iot_device:
        workers.append(IoTWorker(state, args.iot_device, socket_path=args.iot_socket, management=manager, home=home))
    elif args.serial_port:
        workers.append(ArduinoWorker(state, args.serial_port, home=home))
    if args.vision:
        workers.append(VisionWorker(state, args.gesture_model, args.pose_model,
                                    rotation=args.camera_rotation, fps=args.vision_fps))
    app = create_app(state, management=manager)
    return ApplicationRuntime(state, manager, app, tuple(workers), home)
