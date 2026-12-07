#!/usr/bin/env python3
"""测 /get_jpeg_images 单次耗时随 quality / 并发数的变化，找吞吐上限。"""
import subprocess
import sys
import time
import json


def call_once(quality=45, workers=1):
    """调一次服务，返回耗时（秒）。"""
    t0 = time.time()
    cmd = [
        "aorta", "service", "call", "/get_jpeg_images",
        json.dumps({"quality": quality}),
    ]
    r = subprocess.run(cmd, capture_output=True, timeout=30)
    return time.time() - t0, len(r.stdout)


if __name__ == "__main__":
    for q in (20, 30, 45, 60):
        ts = []
        for _ in range(5):
            el, n = call_once(q)
            ts.append(el)
        ts.sort()
        print("quality=%-3d 单次中位 %.3fs (min %.3f max %.3f) 输出 %d B"
              % (q, ts[len(ts) // 2], ts[0], ts[-1], n))
