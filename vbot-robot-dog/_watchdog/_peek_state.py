import sys
sys.path.insert(0, r"D:\视觉抓取\_watchdog")
import monitor

p = monitor.session_paths()["A"]
evs = monitor.read_events(p)
hits = []
for idx, e in enumerate(evs):
    if e.get("type") == "tool/result":
        t = monitor.text_of(e.get("data", {}).get("message") or {})
        if ("STATE:" in t and "pills" in t) or "JS ERRORS" in t:
            hits.append((idx, t))
print("hits:", len(hits))
for idx, t in hits[-2:]:
    print("=" * 10, "event", idx)
    print(t[:2600])
