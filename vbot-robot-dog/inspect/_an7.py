import numpy as np, cv2
p = r"D:\视觉抓取\inspect\shot_now2.png"
img = cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_COLOR)
h, w = img.shape[:2]
print("size", img.shape, "mean", round(float(img.mean()), 1))
c = img[int(h*0.22):int(h*0.78), int(w*0.27):int(w*0.73)]
g = cv2.cvtColor(c, cv2.COLOR_BGR2GRAY)
hsv = cv2.cvtColor(c, cv2.COLOR_BGR2HSV)
print("cloud-center lit%", round(float((g > 25).mean())*100, 1),
      "colorful%", round(float(((hsv[:, :, 1] > 60) & (hsv[:, :, 2] > 80)).mean())*100, 1))