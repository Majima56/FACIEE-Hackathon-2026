#!/usr/bin/env python3
"""Compatibility entrypoint for the integrated wireless smart-home application.

Software observations: sensors/derived.py
Decisions: policies/gas.py and policies/security.py
Execution boundary: actions/dispatcher.py
Orchestration: core/home.py, owned by core/runtime.py

The old duplicated USB reader, hard-coded UID, implicit RFID toggle and automatic
relay writes are superseded. No physical actuator mapping is configured. This
entrypoint uses main.py's CLI and the same web app, not another controller.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import main

if __name__ == '__main__':
    if not any(arg.split('=')[0] in ('--iot-device', '--device', '--serial-port', '--demo', '--init-management')
               for arg in sys.argv[1:]):
        sys.argv.append('--iot-device')
    main()
