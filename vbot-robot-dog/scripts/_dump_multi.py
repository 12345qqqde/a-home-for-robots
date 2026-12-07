#!/usr/bin/env python3
"""导出 N 包 h265 原始 payload 到文件，供笔记本验证解码。"""
import sys
import time
import zenoh

CFG = "/opt/vita/aorta/edu/edu_session.json5"
KEY = sys.argv[1] if len(sys.argv) > 1 else "aorta/default/pub/image_left_raw/h265_quarter"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/tmp/pkts.bin"
N = int(sys.argv[3]) if len(sys.argv) > 3 else 120

cfg = zenoh.Config.from_file(CFG)
zs = zenoh.open(cfg)

pkts = []


def cb(sample):
    if len(pkts) < N:
        pkts.append(bytes(sample.payload))


zs.declare_subscriber(KEY, cb)
t0 = time.time()
while len(pkts) < N and time.time() - t0 < 15:
    time.sleep(0.1)
zs.close()

# 格式：u32 len + payload 重复
import struct
with open(OUT, "wb") as f:
    for p in pkts:
        f.write(struct.pack(">I", len(p)))
        f.write(p)
print("写出 %s 共 %d 包" % (OUT, len(pkts)))
print("首包 %d B 头: %s" % (len(pkts[0]), pkts[0][:48].hex()))
sizes = [len(p) for p in pkts]
print("包大小 min=%d max=%d mean=%.0f" % (min(sizes), max(sizes), sum(sizes) / len(sizes)))
