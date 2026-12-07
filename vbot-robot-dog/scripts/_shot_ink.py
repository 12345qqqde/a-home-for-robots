# Check whether the 3D viewport of the last screenshot actually contains rendered ink.
# The 3D canvas spans the middle of the page; the side panels are excluded.
import sys

import numpy as np
from PIL import Image

path = sys.argv[1] if len(sys.argv) > 1 else r"D:\视觉抓取\inspect\shot_monitor_fix.png"
im = Image.open(path).convert("RGB")
a = np.asarray(im).astype(np.int16)
h, w, _ = a.shape
print("image", w, "x", h)

# middle band, avoiding left panels (~330px) and right panels (~1130px overall at 1600 wide)
x0, x1 = int(w * 0.23), int(w * 0.71)
y0, y1 = int(h * 0.10), int(h * 0.85)
sub = a[y0:y1, x0:x1]
print("region", x0, y0, "->", x1, y1, "shape", sub.shape)

bright = sub.sum(axis=2)
ink = int((bright > 90).sum())
blue = int(((sub[:, :, 2] > sub[:, :, 0] + 25) & (bright > 90)).sum())
print("ink_px", ink, "blue_px", blue, "of", sub.shape[0] * sub.shape[1])
print("max_bright", int(bright.max()), "mean", round(float(bright.mean()), 2))
