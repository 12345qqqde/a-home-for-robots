import numpy as np, cv2
img = cv2.imdecode(np.fromfile(r"D:\视觉抓取\inspect\shot6.png", dtype=np.uint8), cv2.IMREAD_COLOR)
print("shape", img.shape, "mean", round(float(img.mean()),1), "nonzero", round(float((img.max(axis=2)>20).mean())*100,1))
h,w = img.shape[:2]
for name,(y0,y1,x0,x1) in {"TL":(0,h//2,0,w//2),"TR":(0,h//2,w//2,w),"BL":(h//2,h,0,w//2),"BR":(h//2,h,w//2,w)}.items():
    g = cv2.cvtColor(img[y0:y1,x0:x1], cv2.COLOR_BGR2GRAY)
    print(name, "mean", round(float(g.mean()),1), "std", round(float(g.std()),1))
# 色彩分布（判断是否有彩色点云）
hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
mask = (hsv[:,:,1]>60)&(hsv[:,:,2]>80)
print("colorful px", round(float(mask.mean())*100,2), "%")
