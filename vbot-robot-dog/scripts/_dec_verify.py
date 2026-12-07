#!/usr/bin/env python3
"""在笔记本上用真实 h265 包流验证 PyAV 解码，测每帧耗时。"""
import struct
import time

import av
import cv2

data = open("scripts/pkts.bin", "rb").read()
pkts = []
k = 0
while k < len(data):
    n = struct.unpack(">I", data[k : k + 4])[0]
    pkts.append(data[k + 4 : k + 4 + n])
    k += 4 + n
print("读入 %d 包" % len(pkts))


def strip(p):
    j = p.find(b"\x00\x00\x00\x01")
    if j < 0:
        j = p.find(b"\x00\x00\x01")
    return p[j:] if j >= 0 else None


ctx = av.CodecContext.create("hevc", "r")
ok = 0
imgs = []
types = {}
for i, p in enumerate(pkts):
    nal = strip(p)
    if not nal:
        continue
    types[(nal[4] >> 1) & 0x3F] = types.get((nal[4] >> 1) & 0x3F, 0) + 1
    try:
        for fr in ctx.decode(av.Packet(nal)):
            img = fr.to_ndarray(format="bgr24")
            ok += 1
            if len(imgs) < 2:
                imgs.append(img.copy())
    except Exception as e:
        if i < 4:
            print("包%d 异常 %s" % (i, str(e)[:70]))

print("NAL 类型分布:", types)
print("解码成功 %d/%d" % (ok, len(pkts)))
for k, im in enumerate(imgs):
    cv2.imwrite("scripts/dec_%d.jpg" % k, im)
    print("写出 dec_%d.jpg %s mean=%.1f" % (k, im.shape, im.mean()))

if ok:
    ctx2 = av.CodecContext.create("hevc", "r")
    t0 = time.time()
    cnt = 0
    for p in pkts:
        nal = strip(p)
        if not nal:
            continue
        try:
            for fr in ctx2.decode(av.Packet(nal)):
                fr.to_ndarray(format="bgr24")
                cnt += 1
        except Exception:
            pass
    el = time.time() - t0
    print("解码 %.2f ms/帧 -> %.1f fps（%d 帧）" % (el / max(cnt, 1) * 1000, cnt / el, cnt))

    if imgs:
        img = imgs[-1]
        N = 40
        for q in (45, 60, 75):
            t0 = time.time()
            for _ in range(N):
                cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), q])
            e = (time.time() - t0) / N
            print("imencode Q%d %.2f ms -> %.1f fps" % (q, e * 1000, 1 / e))
