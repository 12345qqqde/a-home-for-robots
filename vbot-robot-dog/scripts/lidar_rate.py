"""在狗本机走 loopback 量雷达真实帧间隔（HTTP 本地 ~60ms，够分辨）。"""
import json
import time
import urllib.request


def main():
    seen, gaps, last = [], [], None
    t0 = time.time()
    while time.time() - t0 < 25:
        try:
            s = json.loads(urllib.request.urlopen(
                "http://127.0.0.1:8766/api/state", timeout=5).read())
        except Exception:
            time.sleep(0.05)
            continue
        lt = (s.get("ts") or {}).get("lidar") or 0
        if lt and lt != last:
            if last is not None:
                gaps.append(round(lt - last, 3))
            last = lt
            seen.append(lt)
        time.sleep(0.02)
    gaps.sort()
    span = seen[-1] - seen[0] if len(seen) > 1 else 0
    print("LIDAR " + json.dumps({
        "frames": len(seen), "span_s": round(span, 2),
        "rate_hz": round((len(seen) - 1) / span, 2) if span else 0,
        "gap_min": gaps[0] if gaps else None,
        "gap_med": gaps[len(gaps) // 2] if gaps else None,
        "gap_p90": gaps[int(len(gaps) * 0.9)] if gaps else None,
        "gap_max": gaps[-1] if gaps else None,
        "over_0.6s": sum(1 for g in gaps if g > 0.6),
    }))


if __name__ == "__main__":
    main()
