#!/usr/bin/env python3
"""找 JPEG 采集吞吐的最优点：worker 数与 quality 的扫描。

关键观察：并发越多单次调用越慢（CPU 争用），存在最优点。
"""
import json
import subprocess
import threading
import time

AORTA = "/opt/vita/aorta/bin/aorta"


def body(q):
    return ('{"request":[{"channel_id":0,"width":480,"height":270,"quality":%d,"undistort":false},'
            '{"channel_id":1,"width":480,"height":270,"quality":%d,"undistort":false}]}' % (q, q))


def bench(workers, q, secs=5.0):
    stop = time.time() + secs
    cnt = [0]
    lock = threading.Lock()
    b = body(q)

    def worker():
        local = 0
        while time.time() < stop:
            p = subprocess.run([AORTA, "service", "call", "/get_jpeg_images", b],
                               capture_output=True, timeout=15)
            if p.returncode == 0:
                local += 1
        with lock:
            cnt[0] += local

    ts = [threading.Thread(target=worker) for _ in range(workers)]
    t0 = time.time()
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    el = time.time() - t0
    per_call = cnt[0] / el
    # 每次调用产出左右两帧
    return per_call, per_call * 2, el


if __name__ == "__main__":
    print("worker  quality  调用/s  帧/s(左右合计)  每目fps")
    for q in (20, 30):
        for w in (1, 2, 3, 4, 6):
            calls, frames, el = bench(w, q, 5.0)
            print("%-7d %-8d %-7.1f %-15.1f %.1f"
                  % (w, q, calls, frames, frames / 2))
