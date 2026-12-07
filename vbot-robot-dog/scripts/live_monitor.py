#!/usr/bin/env python3
# 实时监测：电池充电态 + 大脑视觉/交互，每 1.5s 一行，变化高亮
import json, time, urllib.request, sys
DOG = "http://127.0.0.1:8766"
BRAIN = "http://127.0.0.1:8920"
def get(u, t=6):
    try:
        return json.load(urllib.request.urlopen(u, timeout=t))
    except Exception as e:
        return {"_err": str(e)[:50]}
last_chg = None
last_ev = 0
t_end = time.time() + float(sys.argv[1] if len(sys.argv) > 1 else 180)
print("=== 实时监测开始（充电态/视觉/坐下抬爪）===", flush=True)
while time.time() < t_end:
    st = get(DOG + "/api/state")
    b = st.get("bms") or {}
    l = st.get("locomotion") or {}
    chg = b.get("charging")
    br = get(BRAIN + "/api/state")
    v = br.get("vision") or {}
    inter = br.get("interaction") or {}
    flag = ""
    if chg != last_chg:
        flag = "  <<< 充电态变化 %s->%s" % (last_chg, chg)
        last_chg = chg
    line = "[%s] charging=%s cur=%smA soc=%s posture=%s | mode=%s reaching=%s hand=%s conf=%s" % (
        time.strftime("%H:%M:%S"), chg, b.get("current_ma"), b.get("soc"),
        l.get("posture"), br.get("mode"), v.get("reaching"), v.get("hand"),
        v.get("confidence"))
    if inter:
        line += " | sit=%s paw=%s" % (str(inter.get("sit"))[:30], str(inter.get("paw"))[:30])
    print(line + flag, flush=True)
    # 打印新交互事件
    for e in (br.get("events") or []):
        if e.get("t", 0) > last_ev and e.get("kind") in ("interact_start", "paw", "interact_done", "handshake_end", "move", "turn"):
            last_ev = e.get("t", 0)
            print("   EVENT %s %s" % (e.get("kind"), json.dumps({k: e[k] for k in e if k not in ("t", "kind")}, ensure_ascii=False)[:160]), flush=True)
    time.sleep(1.5)
print("=== 监测结束 ===", flush=True)
