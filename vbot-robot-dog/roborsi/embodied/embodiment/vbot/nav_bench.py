"""导航基准：批量跑场景 → 指标统计 → 出图（地图拼图 + 轨迹）。

用法：
    python3 -m roborsi.embodied.embodiment.vbot.nav_bench
    python3 -m roborsi.embodied.embodiment.vbot.nav_bench --scenarios room corridor
    python3 -m roborsi.embodied.embodiment.vbot.nav_bench --gif room
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from typing import Dict, List, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import numpy as np
from PIL import Image, ImageDraw

from roborsi.embodied.embodiment.vbot.mj_sdk import MjVbotSDK
from roborsi.embodied.embodiment.vbot.nav import Navigator, OccupancyGrid
from roborsi.embodied.embodiment.vbot.world_builder import SCENARIOS, write_world

OUT = "/tmp/nav_bench"


def path_len(pts) -> float:
    return float(sum(math.hypot(b[0] - a[0], b[1] - a[1])
                     for a, b in zip(pts, pts[1:])))


def run_scenario(name: str, motion_mode: str = "kinematic",
                 gif: bool = False) -> Dict:
    path, spec = write_world(name, OUT)
    sdk = MjVbotSDK(world=path, start=spec.start, motion_mode=motion_mode)
    half = max(spec.w, spec.h) / 2 + 0.2
    nav = Navigator(sdk, grid=OccupancyGrid(-half, -half, half, half, 0.08))

    t0 = time.perf_counter()
    nav.scan()

    frames: List[Image.Image] = []
    rec = None
    if gif:
        import mujoco

        rec = mujoco.Renderer(sdk.model, 540, 960)
        cam = mujoco.MjvCamera()
        cam.type = mujoco.mjtCamera.mjCAMERA_FREE
        cam.lookat[:] = [0.0, 0.0, 0.2]
        cam.distance = max(spec.w, spec.h) * 1.15
        cam.azimuth = 90
        cam.elevation = -89

        def snap():
            rec.update_scene(sdk.data, cam)
            im = Image.fromarray(rec.render().copy())
            d2 = ImageDraw.Draw(im)
            d2.rectangle([0, 0, im.width, 22], fill=(15, 15, 18))
            q = sdk.get_pose()["odom"]
            d2.text((8, 5), f"{spec.name}  t={len(frames)*0.2:.1f}s  "
                            f"pos=({q['x']:+.2f},{q['y']:+.2f})", fill=(235, 235, 235))
            frames.append(im)

        # 挂钩：每次 navigate 之后抓一帧
        orig = sdk._kin_move_to

        def hooked(target_xy, **kw):
            r = orig(target_xy, **kw)
            snap()
            return r

        sdk._kin_move_to = hooked

    res = nav.goto(spec.goal, max_replans=4)
    wall = time.perf_counter() - t0

    traj = res.get("trajectory") or []
    straight = math.hypot(spec.goal[0] - spec.start[0], spec.goal[1] - spec.start[1])
    planned = path_len(res["plans"][-1]) if res.get("plans") else 0.0
    actual = path_len(traj)

    g = nav.grid
    m = {
        "scenario": name,
        "start": [round(v, 2) for v in spec.start[:2]],
        "goal": [round(v, 2) for v in spec.goal],
        "reached": bool(res.get("ok")),
        "error_m": res.get("error_m"),
        "error_to_snapped_m": res.get("error_to_snapped_m"),
        "attempts": res.get("attempts"),
        "waypoints": len(res["plans"][-1]) if res.get("plans") else 0,
        "straight_m": round(straight, 3),
        "planned_m": round(planned, 3),
        "actual_m": round(actual, 3),
        "efficiency": round(straight / actual, 3) if actual > 1e-6 else None,
        "wall_s": round(wall, 2),
        "map_free": int((g.data == 1).sum()),
        "map_occ": int((g.data == 2).sum()),
        "map_unknown": int((g.data == 0).sum()),
        "motion_mode": motion_mode,
        "reason": res.get("reason") or (res.get("log") or [{}])[-1].get("reason"),
        "stats": nav.stats,
        "gt_min_clearance_m": gt_clearance(spec, traj)[0],
        "gt_penetrations": gt_clearance(spec, traj)[1],
    }
    # 出图
    m["map_png"] = render_map(g, spec, res, os.path.join(OUT, f"map_{name}.png"))
    m["scene_png"] = render_scene(sdk, spec, os.path.join(OUT, f"scene_{name}.png"))
    if gif and frames:
        gp = os.path.join(OUT, f"nav_{name}.gif")
        # 压缩：抽帧到最多 60 帧 + 缩到 640x360（原始 540x960 帧数多时几十 MB）
        step = max(1, len(frames) // 60)
        sel = frames[::step][:60]
        sel = [f.resize((640, 360), Image.BILINEAR) for f in sel]
        sel[0].save(gp, save_all=True, append_images=sel[1:],
                    duration=140, loop=0, optimize=True)
        m["gif"] = gp
        if rec is not None:
            rec.close()
    sdk.close()
    return m


def gt_clearance(spec, traj):
    """用真值几何核查轨迹：最小净空 + 穿入次数。"""
    def d_box(x, y, cx, cy, sx, sy):
        return math.hypot(max(abs(x - cx) - sx, 0.0), max(abs(y - cy) - sy, 0.0))

    worst, inside = 9.9, 0
    for (x, y) in traj:
        for o in spec.obstacles:
            d = (d_box(x, y, o.x, o.y, o.sx, o.sy) if o.kind == "box"
                 else max(0.0, math.hypot(x - o.x, y - o.y) - o.sx))
            worst = min(worst, d)
            inside += int(d <= 0.0)
        for (wx, wy, hsx, hsy) in [
            (spec.w / 2, 0, 0.05, spec.h / 2), (-spec.w / 2, 0, 0.05, spec.h / 2),
            (0, spec.h / 2, spec.w / 2, 0.05), (0, -spec.h / 2, spec.w / 2, 0.05)]:
            d = d_box(x, y, wx, wy, hsx, hsy)
            worst = min(worst, d)
            inside += int(d <= 0.0)
        if spec.person:
            d = max(0.0, math.hypot(x - spec.person[0], y - spec.person[1]) - 0.22)
            worst = min(worst, d)
            inside += int(d <= 0.0)
    return round(worst, 3), inside


def render_map(grid: OccupancyGrid, spec, res: Dict, out: str) -> str:
    # 关键：as_rgb() 的第 0 行是 y 最小值，而 w2p() 用 "ny*scale - r" 把大 y 放在上方。
    # 不翻转就会 y 轴相反 → 真值红框、轨迹与雷达地图全部错位，
    # 看起来就像"轨迹穿墙"（实测轨迹其实 0 次进入障碍）。
    img = Image.fromarray(grid.as_rgb()).transpose(Image.FLIP_TOP_BOTTOM)
    scale = 4
    img = img.resize((grid.nx * scale, grid.ny * scale), Image.NEAREST)
    dr = ImageDraw.Draw(img)

    def w2p(x, y):
        c = int((x - grid.x_min) / grid.res) * scale
        r = int((y - grid.y_min) / grid.res) * scale
        return c, grid.ny * scale - r

    for path in res.get("plans") or []:
        pts = [w2p(x, y) for x, y in path]
        if len(pts) > 1:
            dr.line(pts, fill=(60, 120, 240), width=2)
    traj = res.get("trajectory") or []
    pts = [w2p(x, y) for x, y in traj]
    if len(pts) > 1:
        dr.line(pts, fill=(245, 145, 30), width=4)
    sx, sy = w2p(spec.start[0], spec.start[1])
    gx, gy = w2p(*spec.goal)
    dr.ellipse([sx - 9, sy - 9, sx + 9, sy + 9], fill=(30, 180, 90), outline=(255, 255, 255))
    dr.ellipse([gx - 9, gy - 9, gx + 9, gy + 9], fill=(230, 40, 60), outline=(255, 255, 255))
    # 真值几何叠加（红色描边）：雷达地图可能漏标墙面，
    # 叠加真值后可以一眼看出轨迹到底有没有穿墙
    def rect_px(cx, cy, sx, sy):
        x0, y0 = w2p(cx - sx, cy + sy)
        x1, y1 = w2p(cx + sx, cy - sy)
        return [x0, y0, x1, y1]

    for o in spec.obstacles:
        if o.kind == "box":
            dr.rectangle(rect_px(o.x, o.y, o.sx, o.sy), outline=(255, 60, 60), width=2)
        else:
            x0, y0 = w2p(o.x - o.sx, o.y + o.sx)
            x1, y1 = w2p(o.x + o.sx, o.y - o.sx)
            dr.ellipse([x0, y0, x1, y1], outline=(255, 60, 60), width=2)
    if spec.person:
        x0, y0 = w2p(spec.person[0] - 0.22, spec.person[1] + 0.22)
        x1, y1 = w2p(spec.person[0] + 0.22, spec.person[1] - 0.22)
        dr.ellipse([x0, y0, x1, y1], outline=(255, 60, 60), width=2)

    dr.rectangle([0, 0, img.width, 24], fill=(15, 15, 18))
    ok = "OK" if res.get("ok") else "FAIL"
    dr.text((8, 6), f"{spec.name}  {ok}  err={res.get('error_m')}m  "
                    f"attempts={res.get('attempts')}  blue=plan  orange=actual",
            fill=(235, 235, 235))
    img.save(out)
    return out


def render_scene(sdk: MjVbotSDK, spec, out: str) -> str:
    """俯视全景，机位足够远，不会被墙挡住。"""
    import mujoco

    m, d = sdk.model, sdk.data
    r = mujoco.Renderer(m, 720, 1280)
    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_FREE
    cam.lookat[:] = [0.0, 0.0, 0.2]
    cam.distance = max(spec.w, spec.h) * 1.15
    cam.azimuth = 90
    cam.elevation = -89          # 正俯视
    r.update_scene(d, cam)
    img = r.render()
    Image.fromarray(img).save(out)
    r.close()
    return out


def contact_sheet(paths: List[str], out: str, cols: int = 3) -> str:
    imgs = [Image.open(p) for p in paths if os.path.exists(p)]
    if not imgs:
        return out
    w, h = imgs[0].size
    rows = (len(imgs) + cols - 1) // cols
    sheet = Image.new("RGB", (w * cols, h * rows), (12, 12, 14))
    for i, im in enumerate(imgs):
        sheet.paste(im.resize((w, h)), ((i % cols) * w, (i // cols) * h))
    sheet.save(out)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", nargs="*", default=list(SCENARIOS))
    ap.add_argument("--motion-mode", default="kinematic",
                    choices=["kinematic", "gait"])
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--gif", nargs="*", default=[],
                    help="这些场景额外录过程 GIF（俯视）")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    rows: List[Dict] = []
    maps: List[str] = []
    print("=" * 92)
    print(f"导航基准 | motion_mode={args.motion_mode} | 场景 {len(args.scenarios)} 个")
    print("=" * 92)
    for name in args.scenarios:
        try:
            m = run_scenario(name, args.motion_mode, gif=(name in args.gif))
        except Exception as e:
            print(f"  {name:<10} 异常 {type(e).__name__}: {e}")
            continue
        rows.append(m)
        maps.append(m["map_png"])
        st = m["stats"]
        print(f"  {m['scenario']:<10} {'OK ' if m['reached'] else 'FAIL'} "
              f"err={str(m['error_m']):<6} 规划{m['attempts']:<3} "
              f"直线{m['straight_m']:<5} 实际{m['actual_m']:<5} "
              f"效率{str(m['efficiency'] if m['efficiency'] else '-'):<6} "
              f"移动{st['moves']:<4} 撞停{st['blocked']:<3} "
              f"真值净空{m['gt_min_clearance_m']:<6} 穿入{m['gt_penetrations']:<3} {m['wall_s']}s")

    sheet = contact_sheet(maps, os.path.join(args.out, "contact_sheet.png"))
    rep = os.path.join(args.out, "report.json")
    with open(rep, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=2, default=str)

    n_ok = sum(1 for r in rows if r["reached"])
    print("-" * 92)
    print(f"通过 {n_ok}/{len(rows)}   报告 {rep}")
    print(f"地图拼图 {sheet}")
    return 0 if n_ok == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
