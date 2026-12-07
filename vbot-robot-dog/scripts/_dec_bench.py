#!/usr/bin/env python3
"""验证 CDR payload → NAL → PyAV 解码 → JPEG 的链路与耗时。"""
import time

import av
import cv2
import numpy as np

raw = open("scripts/raw_pkt.bin", "rb").read()


def strip_cdr(p):
    """从 CDR 序列化消息里抠出裸 H265 码流（从首个 4 字节起始码开始）。"""
    i = p.find(b"\x00\x00\x00\x01")
    if i < 0:
        i = p.find(b"\x00\x00\x01")
        if i < 0:
            return None
    return p[i:]


nal = strip_cdr(raw)
print("CDR %d B -> 码流 %d B" % (len(raw), len(nal)))
print("NAL 头:", nal[:12].hex())

ctx = av.CodecContext.create("hevc", "r")
img = None
for _ in range(6):
    try:
        for fr in ctx.decode(av.Packet(nal)):
            img = fr.to_ndarray(format="bgr24")
    except Exception as e:
        print("decode warn:", str(e)[:70])
print("解码图像:", None if img is None else img.shape)

if img is None:
    raise SystemExit("解码失败")

N = 40
t0 = time.time()
for _ in range(N):
    try:
        for fr in ctx.decode(av.Packet(nal)):
            pass
    except Exception:
        pass
dec = (time.time() - t0) / N
print("解码 %.2f ms/帧 -> %.1f fps" % (dec * 1000, 1 / dec))

for q in (45, 60, 75):
    t0 = time.time()
    for _ in range(N):
        cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), q])
    el = (time.time() - t0) / N
    print("imencode Q%-2d %.2f ms -> %.1f fps" % (q, el * 1000, 1 / el))

# 缩放后编码
h, w = img.shape[:2]
for scale in (1.0, 0.75, 0.5):
    small = img if scale == 1.0 else cv2.resize(img, (int(w * scale), int(h * scale)))
    t0 = time.time()
    for _ in range(N):
        ok, e = cv2.imencode(".jpg", small, [int(cv2.IMWRITE_JPEG_QUALITY), 60])
    el = (time.time() - t0) / N
    print("scale %.2f Q60 %.2f ms -> %.1f fps  %dB" % (scale, el * 1000, 1 / el, len(e)))
