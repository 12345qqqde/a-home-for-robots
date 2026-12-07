import numpy as np, cv2
img = cv2.imdecode(np.fromfile(r"D:\视觉抓取\inspect\shot9.png", dtype=np.uint8), cv2.IMREAD_COLOR)
h,w = img.shape[:2]
print("size", img.shape, "mean", round(float(img.mean()),1))
for name,(y0,y1,x0,x1) in {"center":(int(h*0.25),int(h*0.75),int(w*0.28),int(w*0.72)),
                           "mid":(int(h*0.3),int(h*0.7),int(w*0.35),int(w*0.65)),
                           "TL":(60,300,20,330),"TR":(60,420,1250,1590)}.items():
    g = cv2.cvtColor(img[y0:y1,x0:x1], cv2.COLOR_BGR2GRAY)
    print(name, "mean", round(float(g.mean()),1), "max", int(g.max()), "lit%", round(float((g>25).mean())*100,1))
hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
print("colorful center%", round(float(((hsv[int(h*0.25):int(h*0.75),int(w*0.28):int(w*0.72),1]>60)&(hsv[int(h*0.25):int(h*0.75),int(w*0.28):int(w*0.72),2]>80)).mean())*100,2))
