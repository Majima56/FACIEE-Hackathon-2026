"""Development HTTP server lifecycle and background-producer cleanup."""

import logging
from pathlib import Path
import signal
import ssl
import time

from werkzeug.serving import make_server


def _terminate(signum, frame):
    raise KeyboardInterrupt


def load_tls_context(cert, key):
    for label, file in (('certificate (--tls-cert)', cert), ('private key (--tls-key)', key)):
        if not Path(file).is_file():
            raise FileNotFoundError(f'HTTPS {label} file not found: {file}')
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certfile=cert, keyfile=key)
    return context


def serve(app, *, host, port, workers=(), tls_context=None):
    """Bind before acquisition, then serve the manually launched demo until stopped.

    Uses the same Werkzeug development server as Flask.run, with explicit socket
    lifecycle for cleanup of the demo's producers. Must run on the main
    thread. SIGTERM and Ctrl+C close the listener and stop all producers.
    """
    previous_handler = signal.signal(signal.SIGTERM, _terminate)
    started = []
    try:
        # A conflicting port must fail before opening/resetting an Arduino.
        with make_server(host, port, app, threaded=True, ssl_context=tls_context) as server:
            for worker in workers:
                worker.start()
                started.append(worker)
            address = f'[{host}]' if ':' in host else host
            logging.info('Dashboard listening on %s://%s:%s', 'https' if tls_context else 'http', address, port)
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
