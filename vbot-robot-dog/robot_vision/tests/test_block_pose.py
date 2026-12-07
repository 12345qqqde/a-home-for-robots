import unittest

import numpy as np

from robot_vision.core.block_pose import (
    deproject,
    estimate_pose,
    euclidean_cluster,
    fit_plane_ransac,
    principal_yaw,
    remove_outliers,
    voxel_downsample,
)


def rectangle_points(width=0.05, height=0.03, yaw=0.0, z=0.5, n=400, rng=None):
    rng = rng or np.random.default_rng(0)
    local = np.stack(
        [rng.uniform(-width / 2, width / 2, n), rng.uniform(-height / 2, height / 2, n), np.zeros(n)],
        axis=1,
    )
    rot = np.array([[np.cos(yaw), -np.sin(yaw), 0.0], [np.sin(yaw), np.cos(yaw), 0.0], [0.0, 0.0, 1.0]])
    return local @ rot.T + np.array([0.0, 0.0, z])


class TestPlaneFit(unittest.TestCase):
    def test_recovers_horizontal_plane(self):
        pts = rectangle_points(z=0.5)
        centroid, normal, ratio = fit_plane_ransac(pts, threshold=0.003)
        self.assertAlmostEqual(float(normal[2]), -1.0, places=3)
        self.assertAlmostEqual(float(centroid[2]), 0.5, places=3)
        self.assertGreater(ratio, 0.9)

    def test_normal_points_toward_camera(self):
        pts = rectangle_points(z=0.5)
        _, normal, _ = fit_plane_ransac(pts)
        self.assertLessEqual(normal[2], 0.0)


class TestYaw(unittest.TestCase):
    def test_recovers_known_yaw(self):
        for yaw in (0.0, 0.4, 1.1):
            pts = rectangle_points(width=0.06, height=0.02, yaw=yaw)
            _, normal, _ = fit_plane_ransac(pts)
            estimated = principal_yaw(pts, normal)
            err = abs(((estimated - yaw + np.pi / 2) % np.pi) - np.pi / 2)
            self.assertLess(np.degrees(err), 2.0, f"yaw={yaw} 估计 {estimated}")


class TestCluster(unittest.TestCase):
    def test_separates_two_blocks(self):
        a = rectangle_points(width=0.04, height=0.04, z=0.5)
        b = rectangle_points(width=0.04, height=0.04, z=0.5) + np.array([0.2, 0.0, 0.0])
        clusters = euclidean_cluster(np.vstack([a, b]), eps=0.02, min_points=10)
        self.assertEqual(len(clusters), 2)


class TestDeproject(unittest.TestCase):
    def test_points_centered_on_optical_axis(self):
        depth = np.full((4, 4), 0.5, dtype=np.float32)
        pts = deproject(depth, (100.0, 100.0, 1.5, 1.5))
        # 主点在图像中心时，整幅点云的质心应落在光轴上
        self.assertLess(float(np.abs(pts[:, :2].mean(axis=0)).max()), 1e-9)


class TestEstimatePose(unittest.TestCase):
    def test_extent_matches_rectangle(self):
        pts = rectangle_points(width=0.06, height=0.03, z=0.5)
        pose = estimate_pose(pts)
        self.assertAlmostEqual(pose.extent[0], 0.06, places=2)
        self.assertAlmostEqual(pose.extent[1], 0.03, places=2)


class TestPreprocess(unittest.TestCase):
    def test_voxel_reduces_points(self):
        rng = np.random.default_rng(0)
        pts = rng.uniform(0, 0.1, (5000, 3))
        self.assertLess(len(voxel_downsample(pts, 0.005)), 5000)

    def test_remove_outliers_drops_isolated(self):
        pts = rectangle_points(n=300)
        outlier = np.array([[1.0, 1.0, 1.0]])
        kept = remove_outliers(np.vstack([pts, outlier]), k=8)
        self.assertLess(len(kept), len(pts) + 1)


if __name__ == "__main__":
    unittest.main()
