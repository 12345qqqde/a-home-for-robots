import unittest

import numpy as np

from robot_vision.core.face_gate import VoteTracker, quality_gate, select_primary_face


class TestQualityGate(unittest.TestCase):
    def test_rejects_tiny_face(self):
        img = np.full((200, 200, 3), 128, dtype=np.uint8)
        report = quality_gate(img, (0, 0, 20, 20), min_face_size=80)
        self.assertFalse(report.ok)
        self.assertIn("人脸过小", report.reasons)

    def test_rejects_blur(self):
        img = np.full((200, 200, 3), 128, dtype=np.uint8)
        report = quality_gate(img, (10, 10, 190, 190), min_sharpness=60.0)
        self.assertFalse(report.ok)
        self.assertIn("图像模糊", report.reasons)

    def test_rejects_dark(self):
        img = np.full((200, 200, 3), 10, dtype=np.uint8)
        report = quality_gate(img, (10, 10, 190, 190), min_sharpness=0.0, brightness_min=40.0)
        self.assertIn("欠曝", report.reasons)

    def test_accepts_textured_well_lit(self):
        rng = np.random.default_rng(0)
        img = rng.integers(90, 170, (200, 200, 3), dtype=np.uint8)
        report = quality_gate(img, (10, 10, 190, 190), min_sharpness=60.0)
        self.assertTrue(report.ok, msg=str(report.reasons))


class TestVoteTracker(unittest.TestCase):
    def test_requires_agreement(self):
        tracker = VoteTracker(window=5, agree=3)
        self.assertIsNone(tracker.update("alice"))
        self.assertIsNone(tracker.update("alice"))
        self.assertIsNone(tracker.update("bob"))
        self.assertIsNone(tracker.update("alice"))
        self.assertEqual(tracker.update("alice"), "alice")

    def test_rejects_disagreement(self):
        tracker = VoteTracker(window=5, agree=3)
        for name in ("a", "b", "c", "d", "e"):
            self.assertIsNone(tracker.update(name))

    def test_reset(self):
        tracker = VoteTracker(window=3, agree=2)
        tracker.update("alice")
        tracker.reset()
        self.assertIsNone(tracker.update("alice"))


class TestPrimaryFace(unittest.TestCase):
    def test_picks_largest(self):
        faces = [(0, 0, 20, 20), (50, 50, 250, 250)]
        self.assertEqual(select_primary_face(faces), (50, 50, 250, 250))

    def test_empty(self):
        self.assertIsNone(select_primary_face([]))


if __name__ == "__main__":
    unittest.main()
