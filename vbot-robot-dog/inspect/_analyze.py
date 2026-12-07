# -*- coding: utf-8 -*-
"""分析截图：亮度 / 非黑 / 中心区域 / 彩色像素占比。用法：py -3 inspect/_analyze.py <png>"""
import sys

import cv2
import numpy as np

p = sys.argv[1]
im = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_COLOR)
if im is None:
    print("cannot read", p)
    raise SystemExit(1)
h, w = im.shape[:2]
g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
print("shot", w, h, "mean=%.1f" % g.mean(), "nonblack=%.1f%%" % (100 * (g > 18).mean()))
c = g[h // 3:2 * h // 3, w // 4:3 * w // 4]
print("center mean=%.1f lit=%.1f%%" % (c.mean(), 100 * (c > 18).mean()))
col = im.astype(np.int16)
print("colorful=%.1f%%" % (100 * ((np.abs(col[:, :, 0] - col[:, :, 1]) > 25) |
                                   (np.abs(col[:, :, 1] - col[:, :, 2]) > 25)).mean()))
