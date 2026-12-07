"""后台盯着狗自己的上报：机器语播报 + 运动事件 + 姿态/充电变化。

只要它开口说为什么不走，就落盘，不用我在场猜。
输出 out/events.jsonl，每行一条 JSON。
"""
import json
import os
import time
import urllib.request

DOG = "http://127.0.0.1:8766"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "out", "events.jsonl")


def get(p, timeout=25):
    with urllib.request.urlopen(DOG + p, timeout=timeout) as f:
        return json.loads(f.read().decode())


def emit(rec):
    line = json.dumps(rec, ensure_ascii=False)
    print(line, flush=True)
    with open(OUT, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    seen_ml, seen_lo = set(), set()
    last_sig = None
    emit({"kind": "watch_start", "t": time.time()})
    while True:
        try:
            s = get("/api/state")
        except Exception as e:
            time.sleep(3)
            continue
        for r in (s.get("machine_log") or []):
            k = (r.get("t"), r.get("code"), r.get("phase"))
            if k not in seen_ml:
                seen_ml.add(k)
                emit({"kind": "machine_lang", **r})
        for r in (s.get("loco_log") or []):
            k = (r.get("t"), r.get("name"), r.get("reason"))
            if k not in seen_lo:
                seen_lo.add(k)
                emit({"kind": "loco_event", **r})
        loco = s.get("locomotion") or {}
        bms = s.get("bms") or {}
        sig = (loco.get("posture"), loco.get("motion"),
               loco.get("current_action"), bms.get("charge_state"),
               int(bms.get("soc") or 0))
        if sig != last_sig:
            last_sig = sig
            emit({"kind": "state", "t": time.time(), "posture": sig[0],
                  "motion": sig[1], "action": sig[2], "charge": sig[3],
                  "soc": sig[4]})
        time.sleep(1.0)


if __name__ == "__main__":
    main()
