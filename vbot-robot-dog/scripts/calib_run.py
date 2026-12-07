"""真机标定：爬 10cm 把机身自身回波量出来，然后看它到底能不能走。

只信雷达自证（远场位移），不信 SLAM 位姿。
"""
import json
import time
import urllib.request

DOG = "http://127.0.0.1:8766"


def req(path, body=None, timeout=40):
    url = DOG + path
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data,
                               headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=timeout) as f:
        return json.loads(f.read().decode())


def show(tag, d):
    print(tag, json.dumps(d, ensure_ascii=False))


def main():
    st = req("/api/state")
    bms = st.get("bms") or {}
    loco = st.get("locomotion") or {}
    print("BMS", json.dumps(bms, ensure_ascii=False))
    print("LOCO", json.dumps(loco, ensure_ascii=False))
    cs = (bms.get("charge_state") or "").upper()
    plugged = (cs == "CHARGING") if cs else (bms.get("current_ma") or 0) > 200
    if plugged:
        print("!! 真在充电（charge_state=%s），固件禁止身体动作，先拔线" % cs)
        return
    print("充电判定: charge_state=%s current=%s → 未充电（charging 布尔=%s 是粘滞值，忽略）"
          % (cs, bms.get("current_ma"), bms.get("charging")))
    # 唤醒
    for p in ("/api/wake",):
        try:
            show(p, req(p, {}, timeout=40))
        except Exception as e:
            print(p, "ERR", e)
    try:
        show("run_mode", req("/api/run_mode", {"mode": 0}, timeout=40))
    except Exception as e:
        print("run_mode ERR", e)
    time.sleep(3)
    st = req("/api/state")
    print("LOCO2", json.dumps(st.get("locomotion") or {}, ensure_ascii=False))

    print("== 开始标定 ==")
    try:
        show("calib_start", req("/api/auto/calibrate", {}, timeout=40))
    except Exception as e:
        print("calib ERR", e)
        return
    for i in range(30):
        time.sleep(1.0)
        a = req("/api/auto", timeout=30)
        c = a.get("calib") or {}
        sm = a.get("self_model") or a.get("sm") or {}
        print("t=%2d calib=%s" % (i, json.dumps(c, ensure_ascii=False)))
        if c.get("state") not in ("running", None):
            break
    a = req("/api/auto", timeout=30)
    print("GEOM", json.dumps(a.get("geom"), ensure_ascii=False))
    print("SM  ", json.dumps(a.get("self_model") or a.get("sm"),
                             ensure_ascii=False))
    print("LIMITS", json.dumps(a.get("limits"), ensure_ascii=False))


if __name__ == "__main__":
    main()
