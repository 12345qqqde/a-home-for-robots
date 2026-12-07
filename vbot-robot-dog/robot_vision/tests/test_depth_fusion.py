import unittest

import numpy as np

from robot_vision.core.depth_fusion import TemporalFilter, fuse_depth


class TestFuseDepth(unittest.TestCase):
    def test_hole_filled_by_learned(self):
        native = np.array([[1.0, np.nan], [1.0, 1.0]], dtype=np.float32)
        learned = np.full((2, 2), 1.0, dtype=np.float32)
        out = fuse_depth(native, learned)
        self.assertTrue(np.isfinite(out.depth[0, 1]))
        self.assertAlmostEqual(float(out.confidence[0, 1]), 0.5, places=3)
        self.assertEqual(out.hole_fraction, 0.0)

    def test_disagreement_prefers_learned(self):
        native = np.array([[0.5]], dtype=np.float32)
        learned = np.array([[0.6]], dtype=np.float32)
        out = fuse_depth(native, learned, consistency_threshold=0.02)
        self.assertAlmostEqual(float(out.depth[0, 0]), 0.6, places=5)
        self.assertLess(out.confidence[0, 0], 0.95)

    def test_agreement_uses_native(self):
        native = np.array([[0.500]], dtype=np.float32)
        learned = np.array([[0.501]], dtype=np.float32)
        out = fuse_depth(native, learned, consistency_threshold=0.02)
        self.assertAlmostEqual(float(out.depth[0, 0]), 0.5, places=5)
        self.assertAlmostEqual(float(out.confidence[0, 0]), 0.95, places=3)

    def test_both_invalid_stays_invalid(self):
        native = np.array([[np.nan]], dtype=np.float32)
        learned = np.array([[np.nan]], dtype=np.float32)
        out = fuse_depth(native, learned)
        self.assertFalse(np.isfinite(out.depth[0, 0]))
        self.assertEqual(out.hole_fraction, 1.0)

    def test_zero_depth_treated_as_invalid(self):
        native = np.array([[0.0]], dtype=np.float32)
        learned = np.array([[1.0]], dtype=np.float32)
        out = fuse_depth(native, learned)
        self.assertAlmostEqual(float(out.depth[0, 0]), 1.0, places=5)


class TestTemporalFilter(unittest.TestCase):
    def test_smoothing_reduces_noise(self):
        f = TemporalFilter(alpha=0.5, persistence=3)
        rng = np.random.default_rng(0)
        base = np.full((8, 8), 0.6, dtype=np.float32)
        noisy = [base + rng.normal(0, 0.02, base.shape).astype(np.float32) for _ in range(20)]
        out = None
        for frame in noisy:
            out = f.apply(frame)
        self.assertLess(float(np.std(out)), float(np.std(noisy[-1])))

    def test_hole_persisted_then_dropped(self):
        f = TemporalFilter(alpha=0.3, persistence=2)
        f.apply(np.full((2, 2), 0.5, dtype=np.float32))
        hole = np.full((2, 2), np.nan, dtype=np.float32)
        first = f.apply(hole)
        self.assertTrue(np.all(np.isfinite(first)))
        second = f.apply(hole)
        self.assertTrue(np.all(np.isfinite(second)))
        third = f.apply(hole)
        self.assertFalse(np.any(np.isfinite(third)))


if __name__ == "__main__":
    unittest.main()
