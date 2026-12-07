#!/usr/bin/env python3
"""按序喂多包 h265，验证解码器能否出图（单包可能只是 P 帧，缺 SPS/PPS）。"""
import time
import zenoh

CFG = "/opt/vita/aorta/edu/edu_session.json5"
KEY = "aorta/default/pub/image_left_raw/h265_quarter"

cfg = zenoh.Config.from_file(CFG)
zs = zenoh.open(cfg)

pkts = []


def cb(sample):
    if len(pkts) < 90:
        pkts.append(bytes(sample.payload))


zs.declare_subscriber(KEY, cb)
time.sleep(4)
zs.close()
print("收到 %d 包" % len(pkts))

import av
import cv2

ctx = av.CodecContext.create("hevc", "r")
ok = 0
imgs = []
for i, p in enumerate(pkts):
    j = p.find(b"\x00\x00\x00\x01")
    if j < 0:
        continue
    nal = p[j:]
    if i < 3:
        print("包%d len=%d 类型=%d" % (i, len(nal), (nal[4] >> 1) & 0x3F))
    try:
        for fr in ctx.decode(av.Packet(nal)):
            img = fr.to_ndarray(format="bgr24")
            ok += 1
            if len(imgs) < 3:
                imgs.append(img.copy())
    except Exception as e:
        if i < 5:
            print("  包%d 解码异常 %s" % (i, str(e)[:60]))

print("成功解码 %d / %d" % (ok, len(pkts)))
for k, img in enumerate(imgs):
    fn = "scripts/dec_%d.jpg" % k
    cv2.imwrite(fn, img)
    print("写出 %s %s 均值=%.1f" % (fn, img.shape, img.mean()))

if imgs:
    N = 30
    t0 = time.time()
    for _ in range(N):
        for p in pkts[:40]:
            j = p.find(b"\x00\x00\x00\x01")
            if j >= 0:
                try:
                    for fr in ctx.decode(av.Packet(p[j:])):
                        pass
                except Exception:
                    pass
    el = time.time() - t0
    print("批量解码 %.2f ms/包" % (el / (N * 40) * 1000))
