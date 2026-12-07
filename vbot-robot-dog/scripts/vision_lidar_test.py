"""视觉 + 雷达 同时避障检测 —— 真机端到端。

分阶段，每阶段都打印实测证据，任何一步不成立就停在那里并说明，绝不跳过去假装成功。
  S1 等拔线（charging=False）
  S2 唤醒 + 站立 + 等雷达出点
  S3 机身标定（爬 <=10cm，量半宽/鼻端/角半径）
  S4 视觉看一帧（真 GPT 调用）
  S5 自主跑一小段，记录 L0 各闸与视觉否决的联动
"""
import json
import sys
import time
import urllib.request

DOG = "http://127.0.0.1:8766"
L2 = "http://127.0.0.1:8771"


def get(url, timeout=30):
    return json.load(urllib.request.urlopen(url, timeout=timeout))


def post(base, path, body=None, timeout=60):
    r = urllib.request.Request(base + path, data=json.dumps(body or {}).encode(),
                               headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=timeout))


def say(tag, obj):
    print("[%s] %s" % (tag, json.dumps(obj, ensure_ascii=False)), flush=True)


def state():
    return get(DOG + "/api/state", 30)


def main():
    # ---------- S1 等拔线 ----------
    t0 = time.time()
    while time.time() - t0 < 150:
        s = state()
        b = s.get("bms") or {}
        if not b.get("charging"):
            say("S1 拔线确认", {"soc": b.get("soc"), "current_ma": b.get("current_ma"),
                                "charge_state": b.get("charge_state")})
            break
        print("  等待拔线… soc=%s charging=%s I=%smA" %
              (b.get("soc"), b.get("charging"), b.get("current_ma")), flush=True)
        time.sleep(6)
    else:
        say("S1 失败", {"why": "150s 内一直是充电态，固件禁止一切身体动作"})
        return 1

    # ---------- S2 唤醒 + 站立 ----------
    for i in range(3):
        try:
            say("S2 wake", post(DOG, "/api/wake", {}, 40))
        except Exception as e:
            say("S2 wake err", {"e": str(e)[:120]})
        try:
            say("S2 run_mode", post(DOG, "/api/run_mode", {"mode": 0}, 40))
        except Exception as e:
            say("S2 run_mode err", {"e": str(e)[:120]})
        time.sleep(8)
        s = state()
        if (s.get("locomotion") or {}).get("posture") == "STANDING":
            break
    t0 = time.time()
    while time.time() - t0 < 70:
        s = state()
        n = len(s.get("lidar") or [])
        po = (s.get("locomotion") or {}).get("posture")
        if n > 100 and po == "STANDING":
            say("S2 就绪", {"posture": po, "lidar_pts": n,
                            "meta": s.get("lidar_meta")})
            break
        print("  等雷达/站立… posture=%s pts=%d" % (po, n), flush=True)
        time.sleep(5)
    else:
        say("S2 失败", {"why": "雷达无点或未站立", "posture": po, "pts": n})
        return 1

    # ---------- S3 机身标定 ----------
    say("S3 calibrate 发起", post(DOG, "/api/auto/calibrate", {}, 30))
    t0 = time.time()
    while time.time() - t0 < 40:
        a = get(DOG + "/api/auto", 30)
        c = a.get("calib") or {}
        if c.get("state") == "done":
            say("S3 标定结果", c)
            break
        time.sleep(2)
    g = (get(DOG + "/api/auto", 30).get("geom") or {})
    if not g.get("learned"):
        say("S3 未量出", {"geom": g,
                          "说明": "没量出机身就不许自主移动，这是设计；下面只测视觉+雷达感知，不测行走"})
    else:
        say("S3 量出机身", g)

    # ---------- S4 视觉 ----------
    try:
        v = post(L2, "/api/look", {}, 120)
        say("S4 视觉", {k: v.get(k) for k in
                        ("ok", "ms", "accepted", "scene", "blocked", "nearest_m",
                         "glass_or_mirror", "openings", "hand", "_fov_known")})
    except Exception as e:
        say("S4 视觉失败", {"e": str(e)[:200]})
        v = {}

    # ---------- S5 联动 ----------
    say("S5 start", {k: post(DOG, "/api/auto/start", {}, 40).get(k) for k in ("ok", "auto")})
    rows = []
    t0 = time.time()
    while time.time() - t0 < 25:
        a = get(DOG + "/api/auto", 30)
        s = state()
        rows.append({
            "t": round(time.time() - t0, 1),
            "hz": [a.get("hz_l0"), a.get("hz_l1")],
            "out": a.get("out"),
            "front": a.get("front"), "corr": a.get("corridor"),
            "block": {k: n for k, n in (a.get("block") or {}).items() if n},
            "veto": a.get("veto_reason"), "veto_left": a.get("veto_left"),
            "in_pass": a.get("in_passage"),
            "motion": (s.get("locomotion") or {}).get("motion"),
            "pose": [round((s.get("pose") or {}).get("x", 0), 3),
                     round((s.get("pose") or {}).get("y", 0), 3)],
        })
        time.sleep(2.5)
    for r in rows:
        say("S5", r)
    say("S5 stop", post(DOG, "/api/auto/stop", {}, 30))
    a = get(DOG + "/api/auto", 30)
    say("汇总", {"geom": a.get("geom"), "err_ticks": a.get("err_ticks"),
                 "err": a.get("err"), "block": a.get("block"),
                 "vision_acc": (get(L2 + "/api/brain", 20) or {}).get("vision_acc")})
    return 0


if __name__ == "__main__":
    sys.exit(main())