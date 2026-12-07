#!/usr/bin/env python3
"""抓一包 h265 payload 落盘，供本地分析 CDR 结构与解码开销。"""
import time
import zenoh

CFG = "/opt/vita/aorta/edu/edu_session.json5"
KEY = "aorta/default/pub/image_left_raw/h265_quarter"

cfg = zenoh.Config.from_file(CFG)
zs = zenoh.open(cfg)

got = {}


def cb(sample):
    if "p" not in got:
        got["p"] = bytes(sample.payload)


zs.declare_subscriber(KEY, cb)
time.sleep(3)
zs.close()

p = got.get("p")
if p:
    with open("/tmp/raw_pkt.bin", "wb") as f:
        f.write(p)
    print("写出 /tmp/raw_pkt.bin %d 字节" % len(p))
    print("前 64 字节:", p[:64].hex())
else:
    print("没收到")
