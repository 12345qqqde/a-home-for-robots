import unittest

import numpy as np

from robot_vision.core.transforms import (
    approach_rotation,
    invert,
    mat_to_quat,
    quat_to_mat,
    transform_point,
)


class TestQuaternion(unittest.TestCase):
    def test_roundtrip(self):
        m = quat_to_mat(0.1, 0.2, 0.3, np.sqrt(1 - 0.01 - 0.04 - 0.09))
        q = mat_to_quat(m)
        m2 = quat_to_mat(*q)
        self.assertTrue(np.allclose(m, m2, atol=1e-9))

    def test_rotation_matrix_is_orthonormal(self):
        m = quat_to_mat(0.3, -0.2, 0.5, 0.7)
        self.assertTrue(np.allclose(m @ m.T, np.eye(3), atol=1e-9))
        self.assertAlmostEqual(float(np.linalg.det(m)), 1.0, places=9)


class TestTransform(unittest.TestCase):
    def test_transform_point(self):
        m = quat_to_mat(0, 0, 0, 1)
        t = np.array([1.0, 2.0, 3.0])
        p = transform_point(m, t, (1.0, 0.0, 0.0))
        self.assertTrue(np.allclose(p, [2.0, 2.0, 3.0]))

    def test_invert_roundtrip(self):
        m = quat_to_mat(0.2, 0.1, 0.3, 0.9)
        t = np.array([0.4, -0.2, 0.7])
        r_inv, t_inv = invert(m, t)
        p = np.array([0.1, 0.2, 0.3])
        back = transform_point(r_inv, t_inv, transform_point(m, t, p))
        self.assertTrue(np.allclose(back, p, atol=1e-9))


class TestApproachRotation(unittest.TestCase):
    def test_top_down_has_z_pointing_down(self):
        m = approach_rotation((0.0, 0.0, -1.0), yaw=0.0)
        self.assertTrue(np.allclose(m[:, 2], [0.0, 0.0, -1.0], atol=1e-9))

    def test_yaw_rotates_x_axis(self):
        m0 = approach_rotation((0.0, 0.0, -1.0), yaw=0.0)
        m90 = approach_rotation((0.0, 0.0, -1.0), yaw=np.pi / 2)
        dot = abs(float(np.dot(m0[:, 0], m90[:, 0])))
        self.assertLess(dot, 1e-6)

    def test_rejects_zero_vector(self):
        with self.assertRaises(ValueError):
            approach_rotation((0.0, 0.0, 0.0))


if __name__ == "__main__":
    unittest.main()
