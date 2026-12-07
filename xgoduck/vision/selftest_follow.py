#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跟随逻辑自测：不需要鸭子、不需要 cv2，纯算法验证。

    python3 selftest_follow.py

全部通过返回 0；任何一条断言失败会抛错并返回非 0。
"""

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MODULE = os.path.join(HERE, "vision_follow.py")


def load():
    spec = importlib.util.spec_from_file_location("vf", MODULE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    vf = load()
    W, H = 1280, 720
    checks = 0

    def check(name, cond):
        nonlocal checks
        checks += 1
        if not cond:
            raise AssertionError(name)
        print("PASS", name)

    # 1) 右侧远目标：右转 + 前进
    f = vf.Follower(max_vx=0.10, max_wz=0.45, h_desired=0.45, alpha=1.0)
    tw = f.compute({"box": (930, 420, 1030, 560), "conf": 0.8, "cls": 0}, W, H)
    check("右侧目标 wz<0（右转）", tw[2] < 0)
    check("框高 19% 远小于 45% 时 vx>0（前进）", tw[0] > 0)
    check("vy 恒为 0", tw[1] == 0.0)

    # 2) 正中大目标：后退，不转
    f.reset()
    tw = f.compute({"box": (500, 100, 780, 700), "conf": 0.9, "cls": 0}, W, H)
    check("正中大目标 wz≈0", abs(tw[2]) < 1e-9)
    check("正中大目标 vx<0（后退）", tw[0] < 0)

    # 3) 死区：正中且框高 45% -> 零
    f.reset()
    tw = f.compute({"box": (580, 214, 700, 538), "conf": 0.9, "cls": 0}, W, H)
    check("死区内 vx≈0", abs(tw[0]) < 1e-6)
    check("死区内 wz≈0", abs(tw[2]) < 1e-6)

    # 4) 限幅
    f = vf.Follower(max_vx=0.10, max_wz=0.45, alpha=1.0)
    tw = f.compute({"box": (0, 0, 40, 700), "conf": 0.9, "cls": 0}, W, H)
    check("vx 不超过 0.10", -0.10 - 1e-9 <= tw[0] <= 0.10 + 1e-9)
    check("wz 不超过 0.45", -0.45 - 1e-9 <= tw[2] <= 0.45 + 1e-9)

    # 5) 目标丢失归零
    f = vf.Follower(alpha=1.0)
    tw = f.compute(None, W, H)
    check("无目标时全零", tw == (0.0, 0.0, 0.0))

    # 6) 选目标：面积×居中权重，取中间那个
    dets = [
        {"box": (10, 300, 110, 600), "conf": 0.9, "cls": 0},
        {"box": (600, 250, 700, 560), "conf": 0.6, "cls": 0},
    ]
    pick = vf.pick_target(dets, W, H)
    check("选中居中且面积大的框", pick is not None and pick["box"] == (600, 250, 700, 560))

    # 7) 小框丢弃
    tiny = vf.pick_target([{"box": (10, 10, 20, 30), "conf": 0.9, "cls": 0}], W, H)
    check("过小的框被丢弃", tiny is None)

    # 8) 对称性：左右镜像时 wz 反号
    a = vf.Follower(alpha=1.0).compute({"box": (100, 250, 300, 560), "conf": 0.8, "cls": 0}, W, H)
    b = vf.Follower(alpha=1.0).compute({"box": (980, 250, 1180, 560), "conf": 0.8, "cls": 0}, W, H)
    check("左右镜像 wz 反号", a[2] > 0 > b[2])

    print("\n%d 项全部通过" % checks)
    return 0


if __name__ == "__main__":
    sys.exit(main())
