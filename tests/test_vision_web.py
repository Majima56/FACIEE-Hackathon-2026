"""Caretaker video page: in-memory frames, markers and access control."""
import base64
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import MagicMock

from werkzeug.security import generate_password_hash

from ai.camera import CameraFrame
from ai.feed import DEMAND_SECONDS, KEEP, MAX_AGE, LiveFeed
from ai.inference import Inference
from ai.worker import VisionWorker
from core.management import Management, ManagementConfig
from core.state import StateStore
from core.vision import HandSignal, VisionResult
from Interfata.app import create_app

JPEG = b'\xff\xd8fixture-image\xff\xd9'
OVERLAY = {'hands': [{'label': 'Open Palm', 'confidence': .9, 'box': [.1, .1, .2, .3], 'points': [[.1, .1]]}],
           'people': [{'box': [.3, .2, .6, .9], 'points': [[.4, .3], None], 'fall': None}], 'fall': None}


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class LiveFeedTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.feed = LiveFeed(clock=self.clock)

    def test_nothing_is_kept_unless_a_caretaker_watches(self):
        self.assertFalse(self.feed.wanted())
        self.assertFalse(self.feed.publish(1, self.clock.now, JPEG, OVERLAY))
        self.feed.request()
        self.assertTrue(self.feed.publish(1, self.clock.now, JPEG, OVERLAY))
        self.assertEqual(self.feed.latest().sequence, 1)
        self.clock.now += DEMAND_SECONDS + 1
        self.assertFalse(self.feed.wanted())
        self.assertIsNone(self.feed.latest())
        self.feed.request()
        self.assertIsNone(self.feed.latest())  # the old frame was discarded, not hidden

    def test_bounded_valid_and_recent_frames_only(self):
        self.feed.request()
        for sequence in range(1, 6):
            self.feed.publish(sequence, self.clock.now, JPEG, OVERLAY)
        self.assertIsNone(self.feed.frame(1))
        self.assertEqual(self.feed.frame(5).jpeg, JPEG)
        self.assertEqual(sum(self.feed.frame(s) is not None for s in range(1, 6)), KEEP)
        self.assertFalse(self.feed.publish(6, self.clock.now, b'not a jpeg', OVERLAY))
        self.assertFalse(self.feed.publish(7, self.clock.now, '\xff\xd8 text', OVERLAY))
        self.feed.publish(8, self.clock.now - MAX_AGE - 1, JPEG, OVERLAY)
        self.assertIsNone(self.feed.latest())
        self.feed.clear()
        self.assertIsNone(self.feed.frame(5))


class VisionPageTests(unittest.TestCase):
    password = 'fixture-admin-password'

    @classmethod
    def setUpClass(cls):
        cls.password_hash = generate_password_hash(cls.password, method='pbkdf2:sha256:600000')

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / 'management.json'
        path.write_text(json.dumps({'password_hash': self.password_hash, 'secret': '42' * 32}))
        path.chmod(0o600)
        self.state = StateStore(source='iot')
        self.manager = Management(self.state, ManagementConfig.load(path))
        self.clock = Clock()
        self.feed = LiveFeed(clock=self.clock)
        self.client = create_app(self.state, management=self.manager, feed=self.feed).test_client()
        token = base64.b64encode(f'admin:{self.password}'.encode()).decode()
        self.auth = {'Authorization': f'Basic {token}'}

    def get(self, url, **kwargs):
        return self.client.get(url, headers=self.auth, **kwargs)

    def test_caretaker_only(self):
        for url in ('/manage/vision', '/manage/vision/live', '/manage/vision/frame.jpg?seq=1'):
            self.assertEqual(self.client.get(url).status_code, 401)
        self.assertFalse(self.feed.wanted())  # an unauthorised poll does not start publication

    def test_cards_move_from_overview_to_video_page_and_are_escaped(self):
        payload = '<script>alert("test")</script>'
        self.state.publish_vision(VisionResult(payload, hand_signals=(HandSignal(payload, .9),),
                                               possible_fall=False, people_count=0))
        for view in ('basic', 'modern'):
            html = self.get(f'/manage/vision?view={view}').text
            self.assertIn('Persoane în cadru', html)
            self.assertNotIn(payload, html)
            self.assertIn('&lt;script&gt;', html)
            self.assertNotIn('Persoane în cadru', self.get(f'/?view={view}').text)
        modern = self.get('/manage/vision?view=modern').text
        self.assertEqual(modern.count('data-marker-toggle='), 3)
        self.assertIn('vision.js', modern)
        basic = self.get('/manage/vision?view=basic').text
        self.assertNotIn('<script', basic)
        self.assertNotIn('<img', basic)

    def test_live_markers_then_the_matching_frame(self):
        self.assertTrue(self.get('/manage/vision/live').json['camera'])
        self.assertIsNone(self.get('/manage/vision/live').json['frame'])
        self.assertTrue(self.feed.publish(7, self.clock.now - .5, JPEG, OVERLAY))
        data = self.get('/manage/vision/live?lang=ro').json
        frame = data['frame']
        self.assertEqual(frame['sequence'], 7)
        self.assertEqual(frame['age_seconds'], .5)
        self.assertEqual(frame['hands'][0]['label'], 'Palmă deschisă')
        self.assertEqual(frame['people'][0]['points'][1], None)
        self.assertEqual(len(data['cards']), 3)
        response = self.get(frame['url'])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'image/jpeg')
        self.assertEqual(response.data, JPEG)
        self.assertIn('no-store', response.headers['Cache-Control'])
        for bad in ('8', 'x', '-1', '1' * 13, ''):
            self.assertEqual(self.get(f'/manage/vision/frame.jpg?seq={bad}').status_code, 404)
        self.clock.now += DEMAND_SECONDS + 1
        self.assertEqual(self.get(frame['url']).status_code, 404)

    def test_without_live_vision(self):
        client = create_app(self.state, management=self.manager).test_client()
        self.assertFalse(client.get('/manage/vision/live', headers=self.auth).json['camera'])
        self.assertEqual(client.get('/manage/vision/frame.jpg?seq=1', headers=self.auth).status_code, 404)
        self.assertIn('--vision', client.get('/manage/vision?view=modern', headers=self.auth).text)


def landmark(x, y, visibility=1.0):
    point = MagicMock()
    point.x, point.y, point.visibility = x, y, visibility
    return point


class InferenceOverlayTests(unittest.TestCase):
    def engine(self, rotation=0):
        inference = Inference('gestures.task', 'pose.task', rotation=rotation)
        inference.cv, inference.np, inference.mp = MagicMock(), MagicMock(), MagicMock()
        inference.gestures, inference.poses = MagicMock(), MagicMock()
        hand = [landmark(.2, .3), landmark(.25, .45), landmark(float('nan'), .1)]
        inference.gestures.recognize_for_video.return_value = MagicMock(
            hand_landmarks=[hand], gestures=[[MagicMock(category_name='Thumb_Down', score=.88)]])
        body = [landmark(.5, .2 + i / 100, .9) for i in range(33)]
        body[0] = landmark(.5, .1, .2)  # low visibility: omitted, not guessed
        inference.poses.detect_for_video.return_value = MagicMock(pose_landmarks=[body])
        return inference

    def test_overlay_geometry_is_normalised_and_bounded(self):
        inference = self.engine()
        inference.process(CameraFrame(1, 10, JPEG))
        hands, people = inference.overlay['hands'], inference.overlay['people']
        self.assertEqual(hands[0]['label'], 'Thumb Down')
        self.assertEqual(hands[0]['points'], [[.2, .3], [.25, .45], None])
        self.assertEqual(hands[0]['box'], [.2, .3, .25, .45])
        self.assertIsNone(people[0]['points'][0])
        self.assertEqual(len(people[0]['points']), 33)
        self.assertIsNone(people[0]['fall'])  # temporal warm-up
        json.dumps(inference.overlay)  # transportable as-is
        self.assertEqual(inference.frame_jpeg(CameraFrame(1, 10, JPEG)), JPEG)

    def test_rotated_frames_are_reencoded_to_match_markers(self):
        inference = self.engine(rotation=90)
        inference.cv.imencode.return_value = (True, MagicMock(tobytes=lambda: b'\xff\xd8rotated'))
        inference.process(CameraFrame(1, 10, JPEG))
        self.assertEqual(inference.frame_jpeg(CameraFrame(1, 10, JPEG)), b'\xff\xd8rotated')
        self.assertIs(inference.cv.imencode.call_args.args[1], inference.cv.rotate.return_value)


class WorkerFeedTests(unittest.TestCase):
    def run_worker(self, feed):
        state = StateStore()
        camera = MagicMock()
        camera.__enter__.return_value = camera
        camera.next_frame.side_effect = [CameraFrame(3, time.monotonic(), JPEG)]
        engine = MagicMock()
        engine.__enter__.return_value = engine
        engine.process.return_value = VisionResult('test', (), False, 1)
        engine.overlay = OVERLAY
        engine.frame_jpeg.return_value = JPEG
        worker = VisionWorker(state, 'g', 'p', camera_factory=lambda: camera,
                              inference_factory=lambda *a, **k: engine, feed=feed)
        publish = feed.publish
        seen = []

        def publish_and_stop(*args):
            seen.append(publish(*args))
            worker.stop()
        feed.publish = publish_and_stop
        state.publish_vision = lambda *a, **k: None if feed.wanted() else worker.stop()
        worker.start()
        worker.join(timeout=2)
        self.assertFalse(worker.is_alive())
        return engine, seen

    def test_frames_are_offered_only_while_watched_and_cleared_on_stop(self):
        feed = LiveFeed()
        engine, seen = self.run_worker(feed)
        engine.frame_jpeg.assert_not_called()  # nobody watching: no encoding, nothing kept
        self.assertEqual(seen, [])
        feed = LiveFeed()
        feed.request()
        engine, seen = self.run_worker(feed)
        self.assertEqual(seen, [True])
        self.assertIsNone(feed.latest())  # cleared when the worker stopped


if __name__ == '__main__':
    unittest.main()
