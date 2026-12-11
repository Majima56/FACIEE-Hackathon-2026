from pathlib import Path
import unittest
from unittest.mock import patch

from main import parse_args


class ModelPathTests(unittest.TestCase):
    def test_pi_models_are_separate_from_demo_and_working_directory(self):
        with patch('main.Path.home', return_value=Path('/home/dietpi')):
            with patch('os.getcwd', return_value='/tmp/unrelated'):
                args = parse_args(['--vision'])
        self.assertEqual(args.models_dir, Path('/home/dietpi/Hackathon/Hearth-Berry/models'))
        self.assertEqual(args.gesture_model, args.models_dir / 'hands/gesture_recognizer.task')
        self.assertEqual(args.pose_model, args.models_dir / 'pose/pose_landmarker_lite.task')

    def test_shared_directory_and_individual_model_overrides(self):
        args = parse_args(['--models-dir', '/shared/models', '--gesture-model', '/custom/hands.task'])
        self.assertEqual(args.gesture_model, Path('/custom/hands.task'))
        self.assertEqual(args.pose_model, Path('/shared/models/pose/pose_landmarker_lite.task'))


class HistoryArgTests(unittest.TestCase):
    def test_history_defaults_and_disable(self):
        with patch.dict('os.environ', {}, clear=True):
            with patch('main.Path.home', return_value=Path('/home/dietpi')):
                args = parse_args([])
        self.assertEqual(args.history_path,
                         Path('/home/dietpi/.local/state/hearth/history.db'))
        self.assertFalse(args.no_history)

    def test_history_overrides(self):
        args = parse_args(['--no-history', '--history-path', '/tmp/h.db'])
        self.assertTrue(args.no_history)
        self.assertEqual(args.history_path, Path('/tmp/h.db'))


if __name__ == '__main__':
    unittest.main()
