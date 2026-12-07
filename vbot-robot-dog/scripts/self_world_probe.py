# -*- coding: utf-8 -*-
"""自/世界判别：原地转一个角度，看那圈近场弧跟着谁走。

方法：转前转后各抓一帧雷达，把点按极坐标格存成「机身系」和「世界系」两套。
  · 自机回波 → 机身系格子稳定（转了也不变），世界系格子全变
  · 环境障碍 → 世界系格子稳定（钉在原地），机身系格子全变
给出两个重叠率，高的那套就是它的归属。

用法：python scripts\\self_world_probe.py [wz=0.3] [秒数=6]
"""
import json
import math
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:8766"
R_LO, R_HI = 0.15, 0.60          # 只看那圈可疑近场弧
A_BIN, D_BIN = 4.0, 0.03         # 方位 4° × 距离 3cm


def get(p, t=8):
    with urllib.request.urlopen(BASE + p, timeout=t) as r:
        return json.loads(r.read().decode("utf-8"))


def post(p, payload=None, t=10):
    data = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(BASE + p, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=t) as r:
        return json.loads(r.read().decode("utf-8"))


def cells_body(pts):
    out = {}
    for p in pts:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            continue
        x, y = float(p[0]), float(p[1])
        d = math.hypot(x, y)
        if not (R_LO <= d <= R_HI):
            continue
        a = math.degrees(math.atan2(y, x))
        out[(int(a // A_BIN), int(d // D_BIN))] = (x, y, d, a)
    return out


def cells_world(cb, yaw, px, py):
    """把机身系格子中心旋到世界系再取格 —— 狗转了多少度都由 yaw 吸收。"""
    out = {}
    for k, (x, y, d, a) in cb.items():
        wx = px + x * math.cos(yaw) - y * math.sin(yaw)
        wy = py + x * math.sin(yaw) + y * math.cos(yaw)
        wa = math.degrees(math.atan2(wy - py, wx - px))
        out[(int(wa // A_BIN), int(math.hypot(wx - px, wy - py) // D_BIN))] = k
    return out


def grab():
    s = get("/api/state")
    p = s.get("pose") or {}
    return (cells_body(s.get("lidar") or []),
            float(p.get("yaw", 0.0)), float(p.get("x", 0.0)), float(p.get("y", 0.0)),
            s.get("locomotion") or {})


def main():
    wz = float(sys.argv[1]) if len(sys.argv) > 1 else 0.3
    dur = float(sys.argv[2]) if len(sys.argv) > 2 else 6.0

    cb0, yaw0, x0, y0, lc0 = grab()
    print("转前  yaw=%+.1f° pos=(%+.3f,%+.3f) posture=%s 近场弧 %d 格"
          % (math.degrees(yaw0), x0, y0, lc0.get("posture"), len(cb0)))
    if lc0.get("posture") != "STANDING":
        print("!! 不是 STANDING，先跑 scripts\\dog_stand4.sh")
        return 2

    print("\n发 raw 旋转 wz=%.2f 持续 %.1fs ..." % (wz, dur))
    post("/api/vel", {"vx": 0.0, "vy": 0.0, "wz": 0.0, "override_charge": True})
    time.sleep(0.3)
    post("/api/vel", {"vx": 0.0, "vy": 0.0, "wz": wz, "raw": True})
    t0 = time.time()
    while time.time() - t0 < dur:
        time.sleep(0.25)
        post("/api/vel", {"vx": 0.0, "vy": 0.0, "wz": wz, "raw": True})
    post("/api/vel/stop")
    time.sleep(1.2)

    cb1, yaw1, x1, y1, lc1 = grab()
    dyaw = math.degrees(yaw1 - yaw0)
    print("转后  yaw=%+.1f° pos=(%+.3f,%+.3f) posture=%s 近场弧 %d 格"
          % (math.degrees(yaw1), x1, y1, lc1.get("posture"), len(cb1)))
    print("净转角 %+.1f°   净位移 %.3fm" % (dyaw, math.hypot(x1 - x0, y1 - y0)))
    if abs(dyaw) < 5.0:
        print("!! 转角不足 5°，判别不可靠（厂商步态可能没执行）")
        return 2

    # 机身系重叠（自机回波的指纹）
    k0, k1 = set(cb0), set(cb1)
    body_ov = len(k0 & k1) / max(1, min(len(k0), len(k1)))
    # 世界系重叠（环境障碍的指纹）
    w0 = set(cells_world(cb0, yaw0, x0, y0))
    w1 = set(cells_world(cb1, yaw1, x1, y1))
    world_ov = len(w0 & w1) / max(1, min(len(w0), len(w1)))

    print("\n=== 判别 ===")
    print("机身系重叠率 %.2f  (%d/%d)" % (body_ov, len(k0 & k1), min(len(k0), len(k1))))
    print("世界系重叠率 %.2f  (%d/%d)" % (world_ov, len(w0 & w1), min(len(w0), len(w1))))
    if body_ov > world_ov + 0.15:
        print("→ 这圈弧跟着身体转 = 狗自己的回波（头/腿/机身）")
    elif world_ov > body_ov + 0.15:
        print("→ 这圈弧钉在原地 = 真环境障碍（椅腿/桌脚等）")
    else:
        print("→ 两者接近，需加大转角或多次采样再判")

    # 逐方位看：哪些方位跟着身体走、哪些钉在原地
    per = {}
    for k, (x, y, d, a) in cb0.items():
        sec = int(a // 30)
        per.setdefault(sec, [0, 0])
        per[sec][0] += 1
    for k in (k0 & k1):
        per.setdefault(int(cb0[k][3] // 30), [0, 0])[1] += 1
    print("\n=== 逐 30° 扇区：机身系稳定率（转前格数 / 其中转后仍在原格）===")
    for sec in sorted(per):
        n, stay = per[sec]
        if n >= 3:
            print("  %+4d°~%+4d°  n=%3d  稳定=%3d  %.0f%%"
                  % (sec * 30, sec * 30 + 30, n, stay, 100.0 * stay / n))
    return 0


if __name__ == "__main__":
    sys.exit(main())
