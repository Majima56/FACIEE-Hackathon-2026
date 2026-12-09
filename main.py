#!/usr/bin/env python3
"""Run the smart-home dashboard and one background data producer."""

import argparse
import logging

from core.arduino import ArduinoWorker
from core.demo import DemoWorker
from core.state import StateStore
from Interfata.app import create_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: loopback)")
    parser.add_argument("--port", type=int, default=5000, help="HTTP port (default: 5000)")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--serial-port", help="Arduino device, e.g. /dev/ttyACM0; opening may reset it")
    source.add_argument("--demo", action="store_true", help="Use explicitly labelled synthetic readings")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    state = StateStore(demo=args.demo)
    worker = (DemoWorker(state) if args.demo else
              ArduinoWorker(state, args.serial_port) if args.serial_port else None)
    if worker:
        worker.start()
    try:
        # One process, one reader. A reloader would open the Arduino twice.
        create_app(state).run(host=args.host, port=args.port, debug=False, use_reloader=False)
    finally:
        if worker:
            worker.stop()
            worker.join(timeout=3)


if __name__ == "__main__":
    main()
