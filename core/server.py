"""Development HTTP server lifecycle and background-producer cleanup."""

import logging
import signal
import time

from werkzeug.serving import make_server


def _terminate(signum, frame):
    raise KeyboardInterrupt


def serve(app, *, host, port, workers=()):
    """Bind before acquisition, then serve the manually launched demo until stopped.

    Uses the same Werkzeug development server as Flask.run, with explicit socket
    lifecycle for cleanup of the demo's producers. Must run on the main
    thread. SIGTERM and Ctrl+C close the listener and stop all producers.
    """
    previous_handler = signal.signal(signal.SIGTERM, _terminate)
    started = []
    try:
        # A conflicting port must fail before opening/resetting an Arduino.
        with make_server(host, port, app, threaded=True) as server:
            for worker in workers:
                worker.start()
                started.append(worker)
            logging.info("Development dashboard listening on %s:%s", host, port)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for worker in reversed(started):
            worker.stop()
        deadline = time.monotonic() + 3
        for worker in reversed(started):
            worker.join(timeout=max(0, deadline - time.monotonic()))
        signal.signal(signal.SIGTERM, previous_handler)
