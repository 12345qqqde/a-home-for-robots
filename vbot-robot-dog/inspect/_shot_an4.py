import numpy as np, cv2
img = cv2.imdecode(np.fromfile(r"D:\视觉抓取\inspect\shot7.png", dtype=np.uint8), cv2.IMREAD_COLOR)
print("shape", img.shape, "mean", round(float(img.mean()),1))
hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
print("colorful%", round(float(((hsv[:,:,1]>60)&(hsv[:,:,2]>80)).mean())*100,2))
print("lit%", round(float((img.max(axis=2)>20).mean())*100,1))
