# -*- coding: utf-8 -*-
"""gap_scan.py —— 找"刚好够狗过"的口子（用户 2026-12-06 专门留的）。

方法：极坐标扇区分析。把点云按角度分 1° 格，每格取最近点；
连续 N 格最近距离都 > WALL_D 的开带 = 候选口子。口子宽度按
  w = 2 * d_gap * sin(Δang/2)  （口子两端点在墙距离处的弦长）
狗身宽 0.339（官方），需要 w ≥ 狗宽 + 2*余量。

用法：python scripts/gap_scan.py [--margin 0.10] [--wall 1.5]
"""
import argparse
import json
import math
import urllib.request

DOG_W = 0.339  # 官方 STANDING_W


def fetch_lidar(url="http://127.0.0.1:8766/api/state", timeout=10):
    s = json.load(urllib.request.urlopen(url, timeout=timeout))
    lid = s.get("lidar")
    meta = s.get("lidar_meta") or {}
    if isinstance(lid, str):
        lid = json.loads(lid)
    return lid, meta, s


def to_polar(pts):
    out = []
    for p in pts:
        x, y = p[0], p[1]
        r = math.hypot(x, y)
        a = math.degrees(math.atan2(y, x))
        out.append((a, r))
    return out


def scan(pts, wall_d=1.5, min_gap_deg=8.0, dog_w=DOG_W, margin=0.10):
    """返回候选口子列表：bearing中心、角度宽、深度、弦宽、够不够过。"""
    if not pts:
        return []
    pol = to_polar(pts)
    # 1° 角格，取每格最近点（自身腿在近处，墙在远处）
    bins = {}
    for a, r in pol:
        b = round(a)
        if b not in bins or r < bins[b]:
            bins[b] = r
    angs = sorted(bins)
    # 连续开带：距离 > wall_d 的格
    gaps, cur = [], []
    for b in angs:
        if bins[b] > wall_d:
            cur.append(b)
        else:
            if len(cur) >= max(2, int(min_gap_deg)):
                gaps.append(cur)
            cur = []
    if len(cur) >= max(2, int(min_gap_deg)):
        gaps.append(cur)
    res = []
    for g in gaps:
        a0, a1 = g[0], g[-1]
        # 口子边界的实际墙距离（开带两端的格距离）
        d_edge = []
        for b in (a0 - 1, a1 + 1):
            if b in bins:
                d_edge.append(bins[b])
        d_gap = min(d_edge) if d_edge else wall_d
        dang = math.radians(a1 - a0 + 1)  # 至少1格宽
        # 弦宽：两端按墙距离算
        w = 2 * d_gap * math.sin(dang / 2) if dang < math.pi else 2 * d_gap
        res.append({
            "bearing_deg": round((a0 + a1) / 2, 1),
            "ang_range": (a0, a1),
            "ang_w_deg": a1 - a0 + 1,
            "depth_m": round(d_gap, 2),
            "chord_w_m": round(w, 2),
            "need_m": round(dog_w + 2 * margin, 3),
            "passes": w >= dog_w + 2 * margin,
            "slack_cm": round((w - dog_w - 2 * margin) * 100, 1),
        })
    res.sort(key=lambda r: -r["chord_w_m"])
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--margin", type=float, default=0.10)
    ap.add_argument("--wall", type=float, default=1.5)
    ap.add_argument("--min-gap-deg", type=float, default=8.0)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    lid, meta, s = fetch_lidar()
    if lid is None:
        print("no lidar in state")
        return
    if isinstance(lid, dict):
        pts = lid.get("pts") or lid.get("points") or []
    else:
        pts = lid
    gaps = scan(pts, wall_d=a.wall, min_gap_deg=a.min_gap_deg, margin=a.margin)
    out = {
        "n_pts": len(pts),
        "lidar_meta": meta,
        "pose_yaw_deg": round(math.degrees((s.get("pose") or {}).get("yaw", 0)), 1),
        "gaps": gaps,
    }
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print("points=%d  pose_yaw=%.1f  wall_d=%.1f  need_w>=%.3f"
              % (len(pts), out["pose_yaw_deg"], a.wall, DOG_W + 2 * a.margin))
        for i, g in enumerate(gaps[:8]):
            print("gap%d  bearing=%+7.1f°  ang=%d°  depth=%.2fm  chord=%.2fm  %s (slack %+.1fcm)"
                  % (i, g["bearing_deg"], g["ang_w_deg"], g["depth_m"], g["chord_w_m"],
                     "PASS" if g["passes"] else "TOO NARROW", g["slack_cm"]))
        if not gaps:
            print("no gap found at wall_d=%.1f — try --wall 2.0" % a.wall)


if __name__ == "__main__":
    main()
