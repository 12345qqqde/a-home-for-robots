"""导航：激光雷达建图 + A* 规划 + 沿路径执行 + 遇阻重规划。

args:
    x, y        目标点（机器人局部坐标系，米；x 前 y 左）
    world       可选 true，表示 x/y 是世界坐标
    replans     可选，最多重规划次数，默认 3
    return_map  可选 true，把占据栅格一起返回

状态（栅格）挂在 Env 上，跨多次调用累积，机器人走得越多地图越全。
"""
from __future__ import annotations

import math

from ..._common import fail, ok, get_env


def dispatch_runtime(state, args):
    env = get_env(state)
    sdk = env.sdk

    try:
        x = float(args.get("x", 0.0))
        y = float(args.get("y", 0.0))
    except (TypeError, ValueError):
        return fail(state, "x/y 必须是数字")

    if abs(x) > 20 or abs(y) > 20:
        return fail(state, "目标超出合理范围（±20m）")

    # 局部 → 世界
    if args.get("world"):
        goal = (x, y)
    else:
        p = sdk.get_pose()["odom"]
        ca, sa = math.cos(p["yaw"]), math.sin(p["yaw"])
        goal = (p["x"] + x * ca - y * sa, p["y"] + x * sa + y * ca)

    # Env 上挂一个持久的 Navigator（栅格跨调用累积）
    nav = getattr(env, "_navigator", None)
    if nav is None:
        from roborsi.embodied.embodiment.vbot.nav import Navigator, OccupancyGrid

        nav = Navigator(sdk, grid=OccupancyGrid(-3.0, -3.0, 3.0, 3.0, 0.08))
        env._navigator = nav

    try:
        replans = int(args.get("replans", 3) or 3)
    except (TypeError, ValueError):
        replans = 3

    try:
        res = nav.goto(goal, max_replans=replans)
    except Exception as e:
        return fail(state, f"导航异常: {type(e).__name__}: {e}")

    out = {
        "reached": bool(res.get("ok")),
        "goal": [round(goal[0], 3), round(goal[1], 3)],
        "final": [round(res["final"][0], 3), round(res["final"][1], 3)]
                 if res.get("final") else None,
        "error_m": res.get("error_m"),
        "attempts": res.get("attempts"),
        "log": res.get("log"),
        "map_cells": {"free": int((nav.grid.data == 1).sum()),
                      "occupied": int((nav.grid.data == 2).sum()),
                      "unknown": int((nav.grid.data == 0).sum())},
    }
    if args.get("return_map"):
        out["grid_rgb"] = nav.grid.as_rgb().tolist()

    # 把整条轨迹写进长期记忆（不是只记终点）
    try:
        traj = res.get("trajectory") or []
        for i, (tx, ty) in enumerate(traj):
            env.record(f"nav[{i}/{len(traj)}] {tx:+.2f},{ty:+.2f}")
        if not traj:
            env.record(f"navigate_to {goal[0]:+.2f},{goal[1]:+.2f} "
                       f"err={res.get('error_m')}")
    except Exception:
        pass

    if not res.get("ok"):
        return fail(state, f"未到达：距目标 {res.get('error_m')}m", **out)
    return ok(state, **out)
