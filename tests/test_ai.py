import math
import subprocess
import sys
import time
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import MagicMock, patch

from ai.camera import Camera, CameraFrame, JpegParser
from ai.falls import FallRule, FallTracker, PoseFeatures, extract_features
from ai.inference import Inference
from ai.worker import VisionWorker
from core.state import StateStore
from core.vision import HandSignal, VisionResult
from Interfata.app import create_app


def pose(x=.5, y=.5, horizontal=False, visibility=1):
    points = [Obj(x=x, y=y, visibility=visibility) for _ in range(33)]
    for i in (11, 12):
        points[i] = Obj(x=x + .2 if horizontal else x, y=y if horizontal else y - .2,
                        visibility=visibility)
    return points


class ParserTests(unittest.TestCase):
    def test_capture_reader_with_real_child_pipe_and_shutdown(self):
        launch = subprocess.Popen
        def fake_capture(command, **kwargs):
            self.assertIn('--nopreview', command)
            return launch([sys.executable, '-c',
                           "import sys,time; sys.stdout.buffer.write(b'\\xff\\xd8jpeg\\xff\\xd9'); sys.stdout.buffer.flush(); time.sleep(20)"],
                          **kwargs)
        with patch('ai.camera.subprocess.Popen', side_effect=fake_capture) as popen:
            with Camera() as camera:
                frame = camera.next_frame(0, timeout=2)
                self.assertEqual(frame.jpeg, b'\xff\xd8jpeg\xff\xd9')
                self.assertGreater(frame.received_at, 0)
            self.assertIsNotNone(camera.process.poll())
            self.assertFalse(camera.reader.is_alive())
            self.assertEqual(popen.call_count, 1)

    def test_partial_frames_and_latest_complete_only(self):
        parser = JpegParser()
        self.assertIsNone(parser.feed(b'junk\xff'))
        self.assertIsNone(parser.feed(b'\xd8first'))
        self.assertEqual(parser.feed(b'\xff\xd9\xff\xd8second\xff\xd9'), b'\xff\xd8second\xff\xd9')
        self.assertEqual(parser.buffer, b'')

    def test_oversize_frames_are_discarded_and_parser_recovers(self):
        parser = JpegParser(limit=30)
        self.assertIsNone(parser.feed(b'\xff\xd8' + b'x' * 40))
        self.assertLessEqual(len(parser.buffer), 30)
        self.assertEqual(parser.feed(b'\xff\xd8ok\xff\xd9'), b'\xff\xd8ok\xff\xd9')
        self.assertIsNone(parser.feed(b'\xff\xd8' + b'x' * 40 + b'\xff\xd9'))


class FallTests(unittest.TestCase):
    def test_static_horizontal_posture_does_not_trigger_a_fall(self):
        rule = FallRule()
        for now in (0, .6, 1.2, 1.8, 2.4):
            self.assertFalse(rule.update(now, PoseFeatures(.5, .5, 90)))

    def test_rapid_drop_requires_dwell_then_latches_until_upright(self):
        rule = FallRule()
        self.assertFalse(rule.update(10, PoseFeatures(.5, .3, 0)))
        self.assertFalse(rule.update(10.6, PoseFeatures(.5, .5, 80)))
        for now in (11.2, 11.8):
            self.assertFalse(rule.update(now, PoseFeatures(.5, .5, 80)))
        self.assertTrue(rule.update(12.2, PoseFeatures(.5, .5, 80)))
        for now in (12.8, 13.4, 14, 14.6):
            self.assertTrue(rule.update(now, PoseFeatures(.5, .5, 0)))
        self.assertFalse(rule.update(15, PoseFeatures(.5, .5, 0)))

    def test_missing_interval_does_not_count_toward_dwell(self):
        rule = FallRule()
        rule.update(10, PoseFeatures(.5, .3, 0))
        rule.update(10.6, PoseFeatures(.5, .5, 80))
        self.assertFalse(rule.update(13, PoseFeatures(.5, .5, 80)))

    def test_missing_low_confidence_or_nonfinite_landmarks_are_unknown(self):
        self.assertIsNone(extract_features([]))
        self.assertIsNone(extract_features(pose(visibility=.2)))
        self.assertIsNone(extract_features(pose(visibility=None)))
        self.assertIsNone(extract_features(pose(x=math.nan)))
        tracker = FallTracker()
        self.assertIsNone(tracker.update(1, []))
        self.assertIsNone(tracker.update(2, [pose(visibility=.1)]))
        self.assertIsNone(tracker.update(3, [pose()]))
        self.assertFalse(tracker.update(3.6, [pose()]))
        # A cadence too slow for the rapid-drop rule cannot indicate "no fall".
        self.assertIsNone(tracker.update(6, [pose()]))

    def test_pose_order_changes_keep_separate_histories(self):
        tracker = FallTracker()
        tracker.update(10, [pose(x=.2, y=.3), pose(x=.8, y=.3)])
        for now in (10.6, 11.2, 11.8):
            self.assertFalse(tracker.update(now, [pose(x=.8, y=.3), pose(x=.2, y=.5, horizontal=True)]))
        self.assertTrue(tracker.update(12.2, [pose(x=.8, y=.3), pose(x=.2, y=.5, horizontal=True)]))
        # The live view marks only the person whose own history latched; the other
        # has no sample 0.5–0.9 s old at this cadence, so it is unknown, not "no fall".
        self.assertEqual(tracker.pose_flags, [None, True])
        tracker.update(12.3, [pose(x=.2, y=.5, horizontal=True), pose(visibility=.1)])
        self.assertEqual(tracker.pose_flags, [True, None])
        self.assertTrue(tracker.update(12.5, []))
        self.assertEqual(tracker.pose_flags, [])
        self.assertIsNone(tracker.update(15, []))
        self.assertLessEqual(len(tracker.tracks), 8)


class InferenceTests(unittest.TestCase):
    def test_both_models_receive_one_rgb_image_and_count_uses_pose_results(self):
        inference = Inference('gestures.task', 'pose.task', rotation=90)
        inference.cv, inference.np, inference.mp = MagicMock(), MagicMock(), MagicMock()
        inference.gestures, inference.poses = MagicMock(), MagicMock()
        inference.gestures.recognize_for_video.return_value = Obj(
            hand_landmarks=[object()], gestures=[[Obj(category_name='Open_Palm', score=.95)]])
        inference.poses.detect_for_video.return_value = Obj(pose_landmarks=[pose(x=.2), pose(x=.8)])
        result = inference.process(CameraFrame(1, 10, b'jpeg'))
        image = inference.mp.Image.return_value
        inference.gestures.recognize_for_video.assert_called_once_with(image, 10000)
        inference.poses.detect_for_video.assert_called_once_with(image, 10000)
        self.assertEqual(inference.cv.imdecode.call_count, 1)
        self.assertEqual(inference.cv.cvtColor.call_count, 1)
        self.assertEqual(inference.cv.rotate.call_count, 1)
        self.assertEqual(result.people_count, 2)
        self.assertEqual(result.hand_signals, (HandSignal('Open Palm', .95),))
        self.assertIsNone(result.possible_fall)  # temporal warm-up
        # Equal millisecond timestamps must still increase for VIDEO APIs.
        inference.process(CameraFrame(2, 10, b'jpeg'))
        self.assertEqual(inference.poses.detect_for_video.call_args.args[1], 10001)

    def test_empty_frame_results_are_zero_hands_but_unknown_fall(self):
        inference = Inference('gestures.task', 'pose.task')
        inference.cv, inference.np, inference.mp = MagicMock(), MagicMock(), MagicMock()
        inference.gestures, inference.poses = MagicMock(), MagicMock()
        inference.gestures.recognize_for_video.return_value = Obj(hand_landmarks=[], gestures=[])
        inference.poses.detect_for_video.return_value = Obj(pose_landmarks=[])
        result = inference.process(CameraFrame(1, 10, b'jpeg'))
        self.assertEqual(result.people_count, 0)
        self.assertEqual(result.hand_signals, ())
        self.assertIsNone(result.possible_fall)

    def test_missing_models_fail_before_importing_optional_runtime(self):
        with self.assertRaisesRegex(ValueError, 'gesture-model'):
            Inference(None, 'pose.task')
        with self.assertRaisesRegex(FileNotFoundError, 'gesture model missing'):
            with Inference('/nonexistent/gesture.task', 'pose.task'):
                self.fail('Should not open camera')


class WorkerAndStateTests(unittest.TestCase):
    def test_worker_publishes_to_both_views_and_discards_old_input(self):
        state = StateStore()
        camera = MagicMock()
        camera.__enter__.return_value = camera
        camera.next_frame.side_effect = [CameraFrame(1, time.monotonic() - 10, b'old'),
                                         CameraFrame(2, time.monotonic(), b'new')]
        engine = MagicMock()
        engine.__enter__.return_value = engine
        engine.process.return_value = VisionResult('test', (HandSignal('Palm', .9),), True, 2)
        home = MagicMock()
        worker = VisionWorker(state, 'g', 'p', camera_factory=lambda: camera,
                              inference_factory=lambda *a, **k: engine, home=home)
        publish = state.publish_vision
        def publish_and_stop(*args, **kwargs):
            publish(*args, **kwargs)
            worker.stop()
        state.publish_vision = publish_and_stop
        worker.start()
        worker.join(timeout=2)
        self.assertFalse(worker.is_alive())
        engine.process.assert_called_once()
        # Gestures and fall onset reach the household policies from the same result.
        home.consume_vision.assert_called_once_with(engine.process.return_value)
        self.assertEqual(engine.process.call_args.args[0].jpeg, b'new')
        camera.__exit__.assert_called_once()
        self.assertEqual(state.snapshot()['vision']['people_count'], 2)
        cards = create_app(state, protect=False).test_client().get('/api/state?lang=ro').json['presentation']['vision_cards']
        values = [card['value'] for card in cards]
        self.assertIn('Palm', values)
        self.assertIn('Posibilă cădere', values)

    def test_startup_error_is_visible_and_does_not_clear_sensor_values(self):
        state = StateStore()
        state.set_connected(True)
        state.on_sensor_event({'type': 'gas', 'ts': 0, 'raw': 123})
        def fail(*args, **kwargs):
            raise FileNotFoundError('missing model')
        worker = VisionWorker(state, 'g', 'p', inference_factory=fail)
        with self.assertLogs(level='ERROR'):
            worker.start()
            worker.join(timeout=2)
        snapshot = state.snapshot()
        self.assertEqual(snapshot['vision']['status'], 'error')
        self.assertEqual(snapshot['sensors']['gas_raw']['value'], 123)
        client = create_app(state, protect=False).test_client()
        for url in ('/?view=basic', '/?view=modern'):
            self.assertIn('Eroare de procesare', client.get(url).text)

    def test_inference_latency_is_included_in_freshness(self):
        state = StateStore(clock=lambda: 20)
        state.publish_vision(VisionResult('test', people_count=0), captured_at=10)
        self.assertEqual(state.snapshot()['vision']['status'], 'stale')
        self.assertEqual(state.snapshot()['vision']['age_seconds'], 10)
        for at in (21, -1, math.nan, True):
            with self.assertRaises(ValueError):
                state.publish_vision(VisionResult('test'), captured_at=at)


if __name__ == '__main__':
    unittest.main()
