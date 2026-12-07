#!/usr/bin/env python3
"""zenoh 订阅最小验证：能否收到 h265 原始字节。"""
import time
import zenoh

CFG = "/opt/vita/aorta/edu/edu_session.json5"
KEY = "aorta/default/pub/image_right_raw/h265_quarter"

try:
    cfg = zenoh.Config.from_file(CFG)
    print("[t] Config.from_file OK")
except Exception as e:
    print("[t] Config.from_file 失败:", e)
    cfg = zenoh.Config()

zs = zenoh.open(cfg)
print("[t] session OK")

cnt = [0]
first = [None]


def cb(sample):
    try:
        p = bytes(sample.payload)
    except Exception as e:
        print("[t] payload err", e)
        return
    cnt[0] += 1
    if first[0] is None:
        first[0] = (len(p), p[:16].hex())


sub = zs.declare_subscriber(KEY, cb)
print("[t] 已订阅", KEY)
time.sleep(5)
print("[t] 收到", cnt[0], "条")
print("[t] 首包", first[0])
zs.close()
