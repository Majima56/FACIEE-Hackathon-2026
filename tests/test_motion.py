"""Rhythmic-motion (seizure) features on synthetic frames; skipped without numpy."""
import math
import unittest

try:
    import numpy
except ImportError:          # the UI test environment has no numpy
    numpy = None

from ai.motion import MotionRhythm


@unittest.skipUnless(numpy, 'numpy not installed')
class MotionRhythmTests(unittest.TestCase):
    def frames(self, hz, fps=10, seconds=10):
        rhythm = MotionRhythm()
        rhythm.set_box((.25, .25, .75, .75))
        for index in range(fps * seconds):
            t = index / fps
            image = numpy.zeros((120, 160), numpy.uint8)
            if hz:
                # A bright block moving back and forth at `hz`.
                x = int(70 + 25 * math.sin(2 * math.pi * hz * t))
                image[50:70, x:x + 20] = 255
            rhythm.feed(image, t, numpy)
        return rhythm.analyse(seconds, numpy)

    def test_regular_jerking_is_found_in_the_band(self):
        result = self.frames(2.0)
        self.assertAlmostEqual(result['hz'], 2.0, delta=.2)
        self.assertGreater(result['ratio'], .5)
        self.assertGreater(result['energy'], 3)

    def test_slow_movement_is_outside_the_band(self):
        self.assertLess(self.frames(.5)['ratio'], .5)

    def test_still_scene_has_no_energy(self):
        result = self.frames(0)
        self.assertTrue(result is None or result['energy'] < 1)

    def test_no_person_box_means_no_samples(self):
        rhythm = MotionRhythm()
        rhythm.feed(numpy.zeros((10, 10), numpy.uint8), 0, numpy)
        self.assertIsNone(rhythm.analyse(0, numpy))


if __name__ == '__main__':
    unittest.main()
