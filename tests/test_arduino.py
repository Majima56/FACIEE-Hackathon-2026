import os
import unittest

import serial

from core.arduino import ArduinoWorker, load_reader
from core.state import StateStore


@unittest.skipUnless(os.name == "posix", "Pseudo-terminal test requires POSIX")
class SuppliedReaderTests(unittest.TestCase):
    def test_actual_reader_parses_serial_and_recovers_after_bad_input(self):
        master, slave = os.openpty()
        state = StateStore()
        state.set_connected(True)
        try:
            with load_reader()(os.ttyname(slave), baudrate=115200) as reader:
                os.write(master, b'{"ts":1,"type":"boot"}\n')
                self.assertTrue(state.on_sensor_event(reader.read_event()))
                os.write(master, b'{"ts":2,"type":"gas","raw":222}\n')
                state.on_sensor_event(reader.read_event())
                self.assertEqual(state.snapshot()["sensors"]["gas_raw"]["value"], 222)
                os.write(master, b'not-json\n')
                with self.assertLogs(level="WARNING"):
                    self.assertIsNone(reader.read_event())
                os.write(master, b'x' * 1500 + b'\n' + b'{"ts":3,"type":"gas","raw":0}\n')
                self.assertIsNone(reader.read_event())
                self.assertIsNone(reader.read_event())
                self.assertTrue(state.on_sensor_event(reader.read_event()))
                self.assertEqual(state.snapshot()["sensors"]["gas_raw"]["value"], 0)
                # No relay, ping or any other command was written to the device.
                os.set_blocking(master, False)
                with self.assertRaises(BlockingIOError):
                    os.read(master, 100)
        finally:
            os.close(master)
            os.close(slave)


class WorkerTests(unittest.TestCase):
    def test_retry_overflow_recovery_and_shutdown(self):
        state = StateStore()
        calls = []

        class Reader:
            attempts = 0
            closed = False

            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.closed = True

            def read_event(self):
                self.attempts += 1
                if self.attempts == 1:
                    raise OverflowError("Malformed numeric input")
                worker.stop()
                return {"type": "gas", "ts": 1, "raw": 42}

        reader = Reader()

        def factory(port, baudrate):
            calls.append((port, baudrate))
            if len(calls) == 1:
                raise serial.SerialException("Disconnected")
            return reader

        worker = ArduinoWorker(state, "test-device", reader_factory=factory, retry_seconds=.01)
        with self.assertLogs(level="WARNING"):
            worker.start()
            worker.join(timeout=2)
        self.assertFalse(worker.is_alive())
        self.assertTrue(reader.closed)
        self.assertEqual(calls, [("test-device", 115200)] * 2)
        snapshot = state.snapshot()
        self.assertEqual(snapshot["sensors"]["gas_raw"]["value"], 42)
        self.assertEqual(snapshot["serial"]["status"], "disconnected")


if __name__ == "__main__":
    unittest.main()
