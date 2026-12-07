# -*- coding: utf-8 -*-
"""大巡逻：启动自主环 → 目标先给到开阔地 → 到了就清目标自由漫游 → 全程监测。

监测内容（每 5s 一行）：
  位姿 / 累计里程 / 覆盖率 / L0-L1 频率 / want·out / 闸门计数 /
  真撞次数 / 后撤状态 / 卡死禁行 / err

安全边界（都在 autonomy_core 里已实现，本脚本只做观测与超时）：
  · 真撞 = 命令运动中 IMU>2.0g → 立即停 + 后撤 + 记世界系 REAL 点
  · 后撤退不动（远场位移<0.045m）→ 就地停机 + 前向禁行 2s（可转向）
  · 雷达过期 / 失联 → L0 清零
本脚本的兜底：连续 N 秒位移 < 3cm 就报告卡点（不自动硬推）。

用法：
  python scripts\patrol_run.py [秒数=120] [目标距离=3.0] [机身方位=100]
"""
import json
import math
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:8766"


def get(path, timeout=6):
    with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def post(path, payload=None, timeout=12):
    data = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    dur = float(sys.argv[1]) if len(sys.argv) > 1 else 120.0
    gdist = float(sys.argv[2]) if len(sys.argv) > 2 else 3.0
    gang = float(sys.argv[3]) if len(sys.argv) > 3 else 100.0

    st = get("/api/state")
    loco = st.get("locomotion") or {}
    pose = st.get("pose") or {}
    bms = st.get("bms") or {}
    print("=== 起始状态 ===")
    print("posture=%s motion=%s action=%s" % (loco.get("posture"), loco.get("motion"),
                                              loco.get("current_action")))
    print("pose x=%.3f y=%.3f yaw=%.1f°" % (pose.get("x", 0), pose.get("y", 0),
                                            math.degrees(pose.get("yaw", 0))))
    print("lidar_n=%d  soc=%s  charge=%s" % (len(st.get("lidar") or []),
                                             bms.get("soc"), bms.get("charge_state")))
    if loco.get("posture") != "STANDING":
        print("!! 狗不是 STANDING，趴着发速度厂商会忽略 —— 先用 scripts\\dog_stand4.sh 站起来")
        return 2
    if (bms.get("charge_state") or "").upper() == "CHARGING":
        # 充电闸拦死一切运动（raw 也不旁路它）。用户 2026-12-07 明确要跑巡逻，
        # 这里显式旁路并在输出里标明 —— 不静默。
        print("!! charge_state=CHARGING → 显式旁路充电闸（override_charge）")
        post("/api/vel", {"vx": 0.0, "vy": 0.0, "wz": 0.0, "override_charge": True})
        time.sleep(0.3)

    # 目标 = 位姿 + gdist @ (yaw + 机身方位)
    yaw = pose.get("yaw", 0.0)
    wa = yaw + math.radians(gang)
    gx = pose["x"] + gdist * math.cos(wa)
    gy = pose["y"] + gdist * math.sin(wa)
    print("\n=== 启动自主环 ===")
    print("目标 (%.2f, %.2f)  = 机身 %+.0f° 方向 %.1fm  [世界方位 %.1f°]"
          % (gx, gy, gang, gdist, math.degrees(wa)))
    r = post("/api/auto/start", {"goal": [gx, gy], "src": "patrol"})
    if not r.get("ok"):
        print("!! 启动失败: %r" % r)
        return 2
    print("ok=True")

    t0 = time.time()
    last_print = 0.0
    goal_cleared = False
    p0 = (pose["x"], pose["y"])
    last_pos = p0
    last_move_t = t0
    max_speed = 0.0
    prev_t = t0
    prev_p = p0
    rows = []

    print("\n=== 巡逻中（每 5s 一行）===")
    while time.time() - t0 < dur:
        time.sleep(0.5)
        now = time.time()
        try:
            a = get("/api/auto")
            s = get("/api/state")
        except Exception as e:
            print("  !! 读状态失败: %s" % e)
            continue
        p = s.get("pose") or {}
        if p.get("x") is None:
            continue
        cur = (p["x"], p["y"])
        dt = now - prev_t
        if dt > 0.2:
            v = math.hypot(cur[0] - prev_p[0], cur[1] - prev_p[1]) / dt
            max_speed = max(max_speed, v)
            prev_t, prev_p = now, cur
        if math.hypot(cur[0] - last_pos[0], cur[1] - last_pos[1]) > 0.03:
            last_pos, last_move_t = cur, now
        stuck_s = now - last_move_t

        # 到目标附近就清目标，转入自由漫游（真实端点：/api/auto/goal/clear）
        d_goal = math.hypot(gx - cur[0], gy - cur[1])
        if not goal_cleared and d_goal < 0.45:
            try:
                post("/api/auto/goal/clear")
            except Exception as e:
                print("  !! 清目标失败: %s" % e)
            goal_cleared = True
            print("  >>> t=%.0fs 到达目标附近 (d=%.2fm)，转自由漫游"
                  % (now - t0, d_goal))

        if now - last_print >= 5.0:
            last_print = now
            lc = s.get("locomotion") or {}
            blk = a.get("block") or {}
            rec = a.get("recover")
            row = ("t=%3.0fs pos=(%+.2f,%+.2f) yaw=%+6.1f° path=%5.2fm expl=%4.1f%% "
                   "L0=%s L1=%s want=%s out=%s blk=%s coll=%s stall=%.1f%s%s"
                   % (now - t0, cur[0], cur[1], math.degrees(p.get("yaw", 0)),
                      a.get("path_m", 0), a.get("explored_pct", 0),
                      a.get("hz_l0", 0), a.get("hz_l1", 0),
                      a.get("want"), a.get("out"),
                      {k: v for k, v in blk.items() if v},
                      a.get("real_collisions", 0),
                      a.get("stall_hold_left", 0),
                      (" RECOVER=%s" % (rec.get("reason") or rec.get("exit"))) if rec else "",
                      (" ERR=%s" % a.get("err")) if a.get("err") else ""))
            print(row)
            rows.append(row)
            if lc.get("posture") != "STANDING":
                print("  !! posture=%s 不是 STANDING，厂商可能自己趴下了 —— 停巡逻"
                      % lc.get("posture"))
                break
            if stuck_s > 20:
                print("  !! 连续 %.0fs 位移 <3cm，判定卡点 —— 停巡逻" % stuck_s)
                break

    print("\n=== 收工 ===")
    try:
        post("/api/auto/stop")
    except Exception as e:
        print("  stop 失败: %s" % e)
    a = get("/api/auto")
    s = get("/api/state")
    p = s.get("pose") or {}
    end = (p.get("x", 0), p.get("y", 0))
    print("末位姿 (%.3f, %.3f) yaw=%.1f°" % (end[0], end[1],
                                             math.degrees(p.get("yaw", 0))))
    print("净位移 %.2fm  累计里程 %.2fm  最高速 %.2fm/s"
          % (math.hypot(end[0] - p0[0], end[1] - p0[1]), a.get("path_m", 0), max_speed))
    print("覆盖率 %.1f%%  free=%s occ=%s visited=%s"
          % (a.get("explored_pct", 0), a.get("cells_free"), a.get("cells_occ"),
             a.get("cells_visited")))
    print("闸门 %s" % {k: v for k, v in (a.get("block") or {}).items() if v})
    print("真撞 %s 次  后撤 %s 次（退不动 %s 次）"
          % (a.get("real_collisions", 0), a.get("recover_done", 0),
             a.get("recover_stalled", 0)))
    print("real_obs=%s" % (a.get("real_obs") or []))
    print("recover_last=%s" % (a.get("recover_last"),))
    print("err=%r  pick=%s" % (a.get("err"), a.get("pick")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
