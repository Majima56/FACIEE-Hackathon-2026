"""Single serial reader using the supplied module, with interruptible reconnects."""

import importlib.util
import logging
from pathlib import Path
import sys
from threading import Event, Thread


def load_reader():
    """Load the explicit legacy serial reader from the directory with spaces."""
    name = "_supplied_smart_home_pi_v2"
    if name not in sys.modules:
        path = Path(__file__).resolve().parents[1] / "Arduino to Rasp" / "smart_home_pi_v2.py"
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
        except Exception:
            del sys.modules[name]
            raise
    return sys.modules[name].SerialArduinoSensors


class ArduinoWorker(Thread):
    def __init__(self, state, port, *, reader_factory=None, retry_seconds=3):
        super().__init__(name="arduino-reader", daemon=True)
        self.state = state
        self.port = port
        self.reader_factory = reader_factory
        self.retry_seconds = retry_seconds
        self._stopping = Event()

    def stop(self):
        self._stopping.set()

    def run(self):
        import serial

        factory = self.reader_factory or load_reader()
        while not self._stopping.is_set():
            try:
                with factory(self.port, baudrate=115200) as sensors:
                    self.state.set_connected(True)
                    while not self._stopping.is_set():
                        try:
                            event = sensors.read_event()
                        except OverflowError:
                            # The supplied reader converts numbers before our
                            # schema validation. An extreme JSON integer or inf
                            # must not kill the acquisition thread.
                            continue
                        if event is not None:
                            self.state.on_sensor_event(event)
            except (serial.SerialException, OSError):
                # Never log payloads, RFID identifiers or device paths.
                logging.warning("Arduino unavailable; retrying in %s seconds", self.retry_seconds)
            finally:
                self.state.set_connected(False)
            self._stopping.wait(self.retry_seconds)
