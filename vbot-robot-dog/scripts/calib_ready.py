"""等狗真站起来 + 雷达真新鲜，再标定。不满足就重试唤醒，不硬跑。"""
import json
import time
import urllib.request

DOG = "http://127.0.0.1:8766"


def req(path, body=None, timeout=40):
    r = urllib.request.Request(
        DOG + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=timeout) as f:
        return json.loads(f.read().decode())


def main():
    ok = False
    for attempt in range(6):
        st = req("/api/state")
        loco = st.get("locomotion") or {}
        bms = st.get("bms") or {}
        age = time.time() - ((st.get("ts") or {}).get("lidar") or 0)
        print("try%d posture=%s motion=%s lidar_age=%.2f soc=%s cs=%s"
              % (attempt, loco.get("posture"), loco.get("motion"),
                 age, bms.get("soc"), bms.get("charge_state")))
        cs = (bms.get("charge_state") or "").upper()
        if cs == "CHARGING":
            print("!! 真在充电，先拔线")
            return
        if loco.get("posture") == "STANDING" and age < 1.0:
            ok = True
            break
        try:
            req("/api/wake", {}, timeout=60)
        except Exception as e:
            print("  wake err", e)
        try:
            req("/api/run_mode", {"mode": 0}, timeout=60)
        except Exception as e:
            print("  run_mode err", e)
        time.sleep(6)
    if not ok:
        print("!! 没能进入 STANDING + 雷达新鲜，放弃（不硬跑）")
        return

    print("== 就绪，开始标定 ==")
    print(json.dumps(req("/api/auto/calibrate", {}, timeout=40),
                     ensure_ascii=False))
    for i in range(40):
        time.sleep(1.0)
        a = req("/api/auto", timeout=30)
        c = a.get("calib") or {}
        g = a.get("geom") or {}
        print("t=%2d %s | base_ready=%s base_n=%s move_min=%s moves=%s cells=%s"
              % (i, json.dumps({k: c.get(k) for k in
                                ("state", "dist", "radar_dist", "near", "abort")},
                               ensure_ascii=False),
                 g.get("base_ready"), g.get("base_n"), g.get("move_min"),
                 g.get("moves"), g.get("self_cells")))
        if c.get("state") not in ("running", None):
            break
    a = req("/api/auto", timeout=30)
    print("GEOM", json.dumps(a.get("geom"), ensure_ascii=False))


if __name__ == "__main__":
    main()
