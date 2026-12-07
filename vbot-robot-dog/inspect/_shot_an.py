import numpy as np, cv2
img = cv2.imdecode(np.fromfile(r"D:\视觉抓取\inspect\shot.png", dtype=np.uint8), cv2.IMREAD_COLOR)
h, w = img.shape[:2]
g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
cx0, cx1, cy0, cy1 = int(w*.36), int(w*.74), int(h*.10), int(h*.86)
c = g[cy0:cy1, cx0:cx1]
print("shape", img.shape, "center mean %.1f p99 %.0f" % (c.mean(), np.percentile(c, 99)))
bgr = img[cy0:cy1, cx0:cx1].astype(np.int16); sat = bgr.max(2)-bgr.min(2)
print("colorful px %.2f%%" % (100*np.mean((sat>28)&(bgr.max(2)>60))))
cyan = ((img[:,:,0]>120)&(img[:,:,1]>180)&(img[:,:,2]<140)).mean()
print("cyan %.3f%% dark %.2f%%" % (100*cyan, 100*np.mean(g<12)))
print("left cam panel mean %.1f | right stats mean %.1f" % (g[70:600, 0:340].mean(), g[70:600, w-300:w].mean()))
