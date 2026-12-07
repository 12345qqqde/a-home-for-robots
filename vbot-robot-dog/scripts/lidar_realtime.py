#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""量「雷达到底多不实时」。只读，不改代码。

三个数：
  1. 帧间隔分布 → 真实帧率（决定「一帧间隔里狗能走多远」）
  2. 读到时的数据年龄（now - ts.lidar）→ 桥的转发延迟
  3. 同一个 ts 重复出现多少次 → 桥有没有在重复喂同一帧
"""
import json
import time
import urllib.request

DOG = "http://127.0.0.1:8766"


def get(p, timeout=4):
    try:
        return json.loads(urllib.request.urlopen(DOG + p, timeout=timeout).read())
    except Exception:
        return None


def main(span=30.0):
    t0 = time.time()
    last_ts = None
    gaps = []
    ages = []
    repeats = 0
    reads = 0
    seen = set()
    while time.time() - t0 < span:
        s = get("/api/state")
        if not s:
            time.sleep(0.05)
            continue
        ts = (s.get("ts") or {}).get("lidar")
        if ts is None:
            time.sleep(0.05)
            continue
        now = time.time()
        reads += 1
        ages.append(now - ts)
        if ts == last_ts:
            repeats += 1
        else:
            if last_ts is not None:
                gaps.append(ts - last_ts)
            last_ts = ts
            seen.add(ts)
        time.sleep(0.04)

    if not gaps:
        print("!! 没读到雷达帧")
        return
    gaps.sort()
    ages.sort()
    n = len(gaps)
    m = len(ages)
    mean = sum(gaps) / n
    print("=== 采样 %.0fs：读 %d 次，雷达换帧 %d 次 ===" % (span, reads, n + 1))
    print("帧间隔  min=%.3f  p50=%.3f  p90=%.3f  max=%.3f   → 平均 %.2f Hz"
          % (gaps[0], gaps[n // 2], gaps[int(n * 0.9)], gaps[-1], 1.0 / mean))
    print("数据年龄 min=%.3f  p50=%.3f  p90=%.3f  max=%.3f   （读到时这帧已经多老）"
          % (ages[0], ages[m // 2], ages[int(m * 0.9)], ages[-1]))
    print("同一帧被重复读到 %d 次（占 %.0f%%）—— 桥在重复喂旧帧"
          % (repeats, 100.0 * repeats / max(1, reads)))

    # 换算：一帧间隔 + 桥延迟之内，狗能走多远
    a = get("/api/auto") or {}
    out = a.get("out") or [0.0, 0.0]
    v = abs(out[0])
    p90 = gaps[int(n * 0.9)]
    age_p90 = ages[int(m * 0.9)]
    print()
    print("=== 换算：狗在「盲窗」里能走多远 ===")
    print("当前命令 vx=%.3f m/s" % v)
    print("盲窗 = 帧间隔 p90 + 桥延迟 p90 = %.3f + %.3f = %.3f s"
          % (p90, age_p90, p90 + age_p90))
    print("盲窗内位移 = %.3f × %.3f = %.3f m"
          % (v, p90 + age_p90, v * (p90 + age_p90)))
    print("机身前缘 TOUCH_D = 0.3065 m，刹车余量 TOUCH_MARGIN = 0.04 m")
    print("→ 结论：刹车律用的 gap=%.2f（=LIDAR_GAP_FLOOR）是否够：%s"
          % (0.60, "够" if 0.60 >= p90 + age_p90 else
             "不够，实际盲窗 %.3f > 0.60" % (p90 + age_p90)))


if __name__ == "__main__":
    import sys
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 30.0)
