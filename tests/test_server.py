import signal
import unittest
from unittest.mock import MagicMock, patch

from core.server import serve


class ServerTests(unittest.TestCase):
    def test_all_started_workers_stop_even_if_later_start_fails(self):
        first, second = MagicMock(), MagicMock()
        second.start.side_effect = RuntimeError('cannot start')
        with patch('core.server.make_server'):
            with self.assertRaises(RuntimeError):
                serve(object(), host='127.0.0.1', port=5000, workers=(first, second))
        first.stop.assert_called_once()
        first.join.assert_called_once()
        second.stop.assert_not_called()

    def test_listener_precedes_worker_then_clean_sigterm(self):
        events = []
        server, worker = MagicMock(), MagicMock()
        worker.start.side_effect = lambda: events.append('worker')

        def listen(*args, **kwargs):
            events.append('listen')
            context = MagicMock()
            context.__enter__.return_value = server
            return context

        def loop():
            events.append('serve')
            signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None)

        server.serve_forever.side_effect = loop
        original_handler = signal.getsignal(signal.SIGTERM)
        with patch('core.server.make_server', side_effect=listen):
            serve(object(), host='127.0.0.1', port=5000, workers=(worker,))
        self.assertEqual(events, ['listen', 'worker', 'serve'])
        worker.stop.assert_called_once()
        self.assertEqual(worker.join.call_count, 1)
        self.assertTrue(0 <= worker.join.call_args.kwargs['timeout'] <= 3)
        self.assertEqual(signal.getsignal(signal.SIGTERM), original_handler)

    def test_bind_failure_never_starts_acquisition(self):
        worker = MagicMock()
        with patch('core.server.make_server', side_effect=OSError('port occupied')):
            with self.assertRaises(OSError):
                serve(object(), host='127.0.0.1', port=5000, workers=(worker,))
        worker.start.assert_not_called()
        worker.stop.assert_not_called()

    def test_server_failure_closes_listener_and_worker(self):
        worker = MagicMock()
        with patch('core.server.make_server') as make:
            make.return_value.__enter__.return_value.serve_forever.side_effect = OSError('server failed')
            with self.assertRaises(OSError):
                serve(object(), host='127.0.0.1', port=5000, workers=(worker,))
            make.return_value.__exit__.assert_called_once()
        worker.stop.assert_called_once()
        self.assertEqual(worker.join.call_count, 1)
        self.assertTrue(0 <= worker.join.call_args.kwargs['timeout'] <= 3)


if __name__ == '__main__':
    unittest.main()
