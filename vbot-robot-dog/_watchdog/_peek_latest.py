import sys
sys.path.insert(0, r"D:\视觉抓取\_watchdog")
import monitor

for sid, p in monitor.session_paths().items():
    evs = monitor.read_events(p)
    says = []
    for idx, e in enumerate(evs):
        if e.get("type") == "assistant/message":
            t = monitor.text_of(e.get("data", {}).get("message") or {}).strip()
            if t:
                says.append((idx, t))
    print("=" * 18, sid, "events:", len(evs), "says:", len(says))
    for idx, t in says[-2:]:
        print("[%d] %s" % (idx, t[:1300].replace("\n", " | ")))
        print("-" * 6)
