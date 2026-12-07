"""端到端验收：视觉找口子 → 登记到狗 → L0 走廊判据决定钻不钻。
用电量无关的路径：直接调 /api/look，再看狗上的 passages / corridor。
"""
import json, time, urllib.request

L2 = "http://127.0.0.1:8771"
DOG = "http://127.0.0.1:8766"


def post(base, p, o=None, t=90):
    r = urllib.request.Request(base + p, data=json.dumps(o or {}).encode(),
                               headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=t).read())


def get(base, p, t=20):
    return json.loads(urllib.request.urlopen(base + p, timeout=t).read())


t = time.time()
j = post(L2, "/api/look")
print("look %d ms  ok=%s  accepted=%s" % ((time.time() - t) * 1000, j.get("ok"), j.get("accepted")))
v = j.get("vision") or {}
if not j.get("ok"):
    print("ERR", j.get("err"))
else:
    print("  scene:", v.get("scene"))
    print("  blocked:", v.get("blocked"), " nearest_m:", v.get("nearest_m"),
          " glass:", v.get("glass_or_mirror"))
    print("  hand:", json.dumps(v.get("hand"), ensure_ascii=False))
    print("  openings(raw):", json.dumps(v.get("openings"), ensure_ascii=False))
    print("  items(机体系角度):", json.dumps(v.get("_items"), ensure_ascii=False))

a = get(DOG, "/api/auto")
print("\n狗上状态:")
print("  passages:", json.dumps(a.get("passages"), ensure_ascii=False))
print("  corridor:", a.get("corridor"), " in_passage:", a.get("in_passage"))
print("  front:", a.get("front"), " front_nth:", a.get("front_nth"))
print("  veto_left:", a.get("veto_left"), a.get("veto_reason"))
print("  block:", json.dumps(a.get("block"), ensure_ascii=False))
lim = a.get("limits") or {}
print("  limits:", json.dumps({k: lim.get(k) for k in
      ("self_hard_r", "hard_d", "front_stop_d", "panic_d", "turn_stop_d",
       "body_w", "body_margin", "lidar_to_nose")}, ensure_ascii=False))
print("  可达性自检: hard_d>self_hard_r =", lim.get("hard_d", 0) > lim.get("self_hard_r", 9),
      " front_stop_d>self_hard_r =", lim.get("front_stop_d", 0) > lim.get("self_hard_r", 9))