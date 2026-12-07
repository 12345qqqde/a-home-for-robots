#!/usr/bin/env python3
"""判定 /get_jpeg_images 的内部锁是全局锁还是每通道独立锁。

若每通道独立：分开调 channel 0 / channel 1 可让双目各自跑满 → 每目帧率翻倍。
若全局：任何并发都被串行化，只能接受 ~14fps 上限。
"""
import json
import subprocess
import sys
import threading
import time

AORTA = "/opt/vita/aorta/bin/aorta"


def body(ch, q=25):
    return ('{"request":[{"channel_id":%d,"width":480,"height":270,"quality":%d,'
            '"undistort":false}]}' % (ch, q))


def call(ch, q=25):
    t0 = time.time()
    p = subprocess.run([AORTA, "service", "call", "/get_jpeg_images", body(ch, q)],
                       capture_output=True, timeout=15)
    return time.time() - t0, p.returncode


def bench(n_threads, channels, secs=4.0):
    """n_threads 个线程，轮流用 channels 里的通道，统计各自成功次数。"""
    cnt = {}
    lock = threading.Lock()
    stop = time.time() + secs

    def worker(idx):
        ch = channels[idx % len(channels)]
        local = 0
        while time.time() < stop:
            el, rc = call(ch)
            if rc == 0:
                local += 1
        with lock:
            cnt[ch] = cnt.get(ch, 0) + local

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(n_threads)]
    t0 = time.time()
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    el = time.time() - t0
    return {c: round(v / el, 1) for c, v in sorted(cnt.items())}, el


if __name__ == "__main__":
    el, rc = call(0)
    print("单次 channel0 耗时 %.3fs rc=%d" % (el, rc))
    el, rc = call(1)
    print("单次 channel1 耗时 %.3fs rc=%d" % (el, rc))

    print("\n-- 4 线程全打 channel0（测全局锁）--")
    r, el = bench(4, [0], 4.0)
    print("   实际耗时 %.1fs  每秒成功 %s 帧" % (el, r))

    print("\n-- 4 线程：2 打 ch0 + 2 打 ch1（测通道独立性）--")
    r, el = bench(4, [0, 1, 0, 1], 4.0)
    print("   实际耗时 %.1fs  每秒成功 %s 帧" % (el, r))

    print("\n-- 8 线程：4 打 ch0 + 4 打 ch1 --")
    r, el = bench(8, [0, 1] * 4, 4.0)
    print("   实际耗时 %.1fs  每秒成功 %s 帧" % (el, r))
