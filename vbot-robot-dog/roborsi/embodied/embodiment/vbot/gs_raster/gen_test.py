"""生成测试用高斯数据（相机前方一片球状分布）。"""
import sys
import numpy as np

n = int(sys.argv[1]) if len(sys.argv) > 1 else 20000
out = sys.argv[2] if len(sys.argv) > 2 else "/tmp/gs_test.bin"
rng = np.random.default_rng(0)
g = np.zeros((n, 16), dtype=np.float32)
g[:, 0:3] = rng.uniform([-2.0, -2.0, 1.5], [2.0, 2.0, 6.0], size=(n, 3))
g[:, 3:6] = rng.uniform(0.02, 0.08, size=(n, 3))
q = rng.normal(size=(n, 4)); q /= np.linalg.norm(q, axis=1, keepdims=True)
g[:, 6:10] = q
g[:, 10:13] = rng.uniform(0.15, 0.95, size=(n, 3))
g[:, 13] = rng.uniform(0.5, 0.95, size=n)
g.tofile(out)
print(f"写出 {n} 个高斯 → {out}")
