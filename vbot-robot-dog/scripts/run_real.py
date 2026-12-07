"""真机短程验证：唤醒 → 起找门任务 → 每 5 秒报一次进度与 LLM 耗时。
用法: python scripts/run_real.py [steps] [vision:1/0] [mode] [watch_secs]
"""
import json
import sys
import time
import urllib.request

OP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
BRAIN = "http://127.0.0.1:8770"
STEPS = int(sys.argv[1]) if len(sys.argv) > 1 else 6
VISION = (sys.argv[2] if len(sys.argv) > 2 else "1") == "1"
MODE = sys.argv[3] if len(sys.argv) > 3 else "door"
WATCH = float(sys.argv[4]) if len(sys.argv) > 4 else 150.0


def req(path, body=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BRAIN + path, data=data,
                               headers={"Content-Type": "application/json"})
    return json.loads(OP.open(r, timeout=timeout).read())


print("== wake ==", flush=True)
try:
    print(json.dumps(req("/api/wake", {}), ensure_ascii=False)[:300], flush=True)
except Exception as e:
    print("wake FAIL", type(e).__name__, str(e)[:120], flush=True)

time.sleep(3)
st = req("/api/state", timeout=40)
print("posture:", (st.get("locomotion") or {}).get("posture"),
      " soc:", (st.get("bms") or {}).get("soc"),
      " charging:", (st.get("bms") or {}).get("charging"), flush=True)

print("== start ==", flush=True)
r = req("/api/patrol/start", {"mode": MODE, "max_steps": STEPS, "vision": VISION})
print(json.dumps(r, ensure_ascii=False)[:300], flush=True)

t0 = time.time()
seen = -1
while time.time() - t0 < WATCH:
    time.sleep(5)
    try:
        j = req("/api/patrol", timeout=30)
    except Exception as e:
        print("poll FAIL", type(e).__name__, str(e)[:80], flush=True)
        continue
    step = j.get("step")
    print(f"[{time.time()-t0:5.0f}s] state={j.get('state')} step={step} "
          f"disp={j.get('displacement')} llm={j.get('llm_secs')}", flush=True)
    if step != seen:
        seen = step
        for e in (j.get("log") or [])[-4:]:
            role = e.get("role")
            txt = str(e.get("content") or e.get("why") or "")[:220]
            print(f"    [{role}] {txt}", flush=True)
    if j.get("state") in ("done", "stopped", "error") and step:
        break

j = req("/api/patrol", timeout=30)
print("== final ==", flush=True)
print("state:", j.get("state"), "step:", j.get("step"),
      "disp:", j.get("displacement"), flush=True)
print("llm_secs:", j.get("llm_secs"), flush=True)
print("door:", json.dumps(j.get("door"), ensure_ascii=False)[:200], flush=True)
m = j.get("map") or {}
print("map known/occ:", m.get("known_cells"), m.get("occ_cells"),
      "frontiers:", len(m.get("frontiers") or []), flush=True)
