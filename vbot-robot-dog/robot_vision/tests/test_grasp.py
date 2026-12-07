import unittest

import numpy as np

from robot_vision.core.grasp import GraspConfig, analytic_grasps, rank_by_reach, select_target
from robot_vision.core.types import BBox, Block


def make_block(confidence=0.9, visibility=1.0, size=(0.04, 0.04, 0.04)):
    return Block(
        id="b1",
        class_id=0,
        class_name="red",
        bbox=BBox(10, 10, 50, 50),
        confidence=confidence,
        centroid=(0.0, 0.0, 0.55),
        size=size,
        yaw=0.3,
        graspable=True,
        visibility=visibility,
        stamp=0.0,
    )


class TestAnalyticGrasps(unittest.TestCase):
    def test_square_prefers_short_side(self):
        grasps = analytic_grasps(make_block(size=(0.05, 0.05, 0.04)), GraspConfig())
        self.assertTrue(grasps)
        self.assertEqual(grasps[0].tag, "short")

    def test_width_includes_margin(self):
        cfg = GraspConfig(width_margin=0.002)
        grasps = analytic_grasps(make_block(size=(0.06, 0.03, 0.04)), cfg)
        self.assertAlmostEqual(grasps[0].width, 0.032, places=6)

    def test_ungraspable_returns_empty(self):
        block = make_block()
        block.graspable = False
        self.assertEqual(analytic_grasps(block, GraspConfig()), [])

    def test_oversize_penalized(self):
        # 两个方向的跨度都超过夹爪开口，才是真正抓不了的
        big = analytic_grasps(make_block(size=(0.12, 0.10, 0.04)), GraspConfig())
        small = analytic_grasps(make_block(size=(0.04, 0.03, 0.04)), GraspConfig())
        self.assertLess(big[0].score, small[0].score)

    def test_visibility_lowers_score(self):
        full = analytic_grasps(make_block(visibility=1.0), GraspConfig())[0]
        half = analytic_grasps(make_block(visibility=0.2), GraspConfig())[0]
        self.assertGreater(full.score, half.score)


class TestRankByReach(unittest.TestCase):
    def test_no_transform_keeps_all(self):
        grasps = analytic_grasps(make_block(), GraspConfig())
        self.assertEqual(len(rank_by_reach(grasps)), len(grasps))

    def test_reach_filters_far_grasps(self):
        grasps = analytic_grasps(make_block(), GraspConfig())
        far = np.eye(3)
        far_tf = (far, np.array([0.0, 0.0, 5.0]))
        self.assertEqual(rank_by_reach(grasps, camera_to_base=far_tf, reach_limit=0.6), [])


class TestSelectTarget(unittest.TestCase):
    def test_picks_highest_confidence(self):
        a = make_block(confidence=0.4)
        a.id = "a"
        b = make_block(confidence=0.9)
        b.id = "b"
        self.assertEqual(select_target([a, b]).id, "b")

    def test_respects_target_class(self):
        a = make_block(confidence=0.9)
        a.class_name = "red"
        b = make_block(confidence=0.5)
        b.class_name = "green"
        chosen = select_target([a, b], target_class="green")
        self.assertEqual(chosen.class_name, "green")

    def test_skips_ungraspable(self):
        block = make_block()
        block.graspable = False
        self.assertIsNone(select_target([block]))


if __name__ == "__main__":
    unittest.main()
