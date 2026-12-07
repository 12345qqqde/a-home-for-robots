"""视觉可行性测量：写任何视觉闭环控制代码之前，先跑这个。

2026-12-06 教训：视觉闭环重写了 4 版才发现 logo 只有 ~200px、每度位移低于检测噪声。
本工具 2 分钟给出 GO / NO-GO，避免再为不可行的感知写控制代码。

测量项：
  1) 每帧红块数（干扰物多不多）
  2) 目标块像素尺寸与静态噪声（连取 N 帧，位置抖动）
  3) 每度位移（jog J1/J2 各 +4°，跟踪同一块，测完自动复原）

判定（阈值可用参数改）：
  GO:  目标 >= --min-px(500) 且 最大位移/度 >= --min-gain(0.02) 且 噪声 < --max-noise(0.01)
用法：
  python3 vision_feasibility.py             # 全套（含 jog，测完复原）
  python3 vision_feasibility.py --no-jog    # 只测静态项，不动机械臂
"""
import argparse
import math
import time

import vision_ctl as V
import arm_ctl as A


def blobs():
    return V._red_blobs(V.decode(V.grab_frame()))


def pick(bs, ref):
    """选离 ref 最近的块；ref=None 选最靠画面中心的。"""
    if not bs:
        return None
    if ref is None:
        return min(bs, key=lambda b: (b["x"] - 0.5) ** 2 + (b["y"] - 0.45) ** 2)
    cands = [b for b in bs if math.hypot(b["x"] - ref["x"], b["y"] - ref["y"]) < 0.12]
    return min(cands, key=lambda b: math.hypot(b["x"] - ref["x"], b["y"] - ref["y"])) if cands else None


def joints():
    p = A._connect()
    try:
        return A._joints(p)
    finally:
        p.DisconnectPort()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=int, default=6)
    ap.add_argument("--no-jog", action="store_true")
    ap.add_argument("--min-px", type=float, default=500)
    ap.add_argument("--min-gain", type=float, default=0.02)
    ap.add_argument("--max-noise", type=float, default=0.01)
    a = ap.parse_args()

    # --- 1) 静态测量 ---
    seq = []
    for _ in range(a.frames):
        seq.append(blobs())
        time.sleep(0.6)
    print("[1] 每帧红块数:", [len(bs) for bs in seq])

    target = None
    for bs in seq:
        target = pick(bs, target) or target
    noise = 0.0
    if target:
        pts = []
        for bs in seq:
            t = pick(bs, target)
            if t:
                pts.append((t["x"], t["y"]))
        if len(pts) >= 3:
            xs = [q[0] for q in pts]
            ys = [q[1] for q in pts]
            noise = (max(xs) - min(xs) + max(ys) - min(ys)) / 2.0
        print("[2] 目标块: area=%dpx pos=(%.3f,%.3f) 静态噪声=%.4f" %
              (target["area"], target["x"], target["y"], noise))
    else:
        print("[2] 目标块: 没有稳定红块")

    # --- 2) 每度位移 ---
    gains = {}
    if a.no_jog:
        print("[3] 跳过 jog 测量")
    else:
        for joint in (1, 2):
            base = pick(blobs(), target) or target
            j0 = joints()
            said = A.run_json({"action": "jog", "joint": joint, "deg": 4, "limit": 5})
            time.sleep(1.0)
            after = pick(blobs(), base) if base else None
            said2 = A.run_json({"action": "jog", "joint": joint, "deg": -4, "limit": 5})
            time.sleep(1.0)
            if said:
                print("[3] J%d 出发: %s | 复原: %s" % (joint, said, said2))
            if base and after:
                d = math.hypot(after["x"] - base["x"], after["y"] - base["y"])
                gains[joint] = d / 4.0
                print("[3] J%d +4°: 位移 %.3f -> %.3f/度（角度 %.1f -> %.1f）" %
                      (joint, d, gains[joint], j0[joint - 1], joints()[joint - 1] + 4))
            else:
                gains[joint] = 0.0
                print("[3] J%d +4°: 跟丢目标，记 0" % joint)

    # --- 3) 判定 ---
    reasons = []
    ok = True
    area = target["area"] if target else 0
    if area < a.min_px:
        ok = False
        reasons.append("目标块 %dpx < %.0fpx（太小，定位噪声压不住）" % (area, a.min_px))
    best_gain = max(gains.values()) if gains else 0.0
    if not a.no_jog and best_gain < a.min_gain:
        ok = False
        reasons.append("最大位移/度 %.3f < %.3f（闭环步长会低于噪声）" % (best_gain, a.min_gain))
    if noise > a.max_noise:
        ok = False
        reasons.append("静态噪声 %.4f > %.4f（目标不稳）" % (noise, a.max_noise))
    print("=== 判定: %s ===" % ("GO" if ok else "NO-GO"))
    for r in reasons:
        print("  不达标:", r)


if __name__ == "__main__":
    main()
