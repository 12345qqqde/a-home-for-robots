import numpy as np, cv2
img = cv2.imdecode(np.fromfile(r"D:\视觉抓取\inspect\shot4.png", dtype=np.uint8), cv2.IMREAD_COLOR)
h, w = img.shape[:2]; g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
cx0, cx1, cy0, cy1 = int(w*.36), int(w*.74), int(h*.10), int(h*.86)
c = g[cy0:cy1, cx0:cx1]
print("center mean %.1f p99 %.0f nonzero>25: %.2f%%" % (c.mean(), np.percentile(c,99), 100*np.mean(c>25)))
