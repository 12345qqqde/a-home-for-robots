import numpy as np, cv2
img = cv2.imdecode(np.fromfile(r"D:\视觉抓取\inspect\shot_now.png", dtype=np.uint8), cv2.IMREAD_COLOR)
h,w = img.shape[:2]
print("size", img.shape, "mean", round(float(img.mean()),1))
g = cv2.cvtColor(img[int(h*0.25):int(h*0.75),int(w*0.28):int(w*0.72)], cv2.COLOR_BGR2GRAY)
hsv = cv2.cvtColor(img[int(h*0.25):int(h*0.75),int(w*0.28):int(w*0.72)], cv2.COLOR_BGR2HSV)
print("center lit%", round(float((g>25).mean())*100,1), "colorful%", round(float(((hsv[:,:,1]>60)&(hsv[:,:,2]>80)).mean())*100,1))
