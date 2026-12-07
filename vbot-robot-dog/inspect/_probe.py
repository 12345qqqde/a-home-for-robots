import urllib.request, numpy as np, cv2
u = lambda p: urllib.request.urlopen("http://127.0.0.1:8766/api/"+p, timeout=8).read()
lb, rb = u("left.jpg"), u("right.jpg")
L = cv2.imdecode(np.frombuffer(lb, np.uint8), cv2.IMREAD_COLOR)
R = cv2.imdecode(np.frombuffer(rb, np.uint8), cv2.IMREAD_COLOR)
print("L", L.shape, "R", R.shape)
g1 = cv2.cvtColor(L, cv2.COLOR_BGR2GRAY); g2 = cv2.cvtColor(R, cv2.COLOR_BGR2GRAY)
fx = f  = 0
import math
# calibration from 1920-wide: FX0=788.193, CX0=957.284, CY0=538.738, BASE=0.0695
s = L.shape[1]/1920.0
FX0,FY0,CX0,CY0,BASE = 788.193359375, 788.234619140625, 957.283996582031, 538.738179688, 0.0695
fx0, fy0, cx0, cy0 = FX0*s, FY0*s, CX0*s, CY0*s
print("scaled fx=%.2f cx=%.2f cy=%.2f" % (fx0,cx0,cy0))
nd = 64
sg = cv2.StereoSGBM_create(minDisparity=0, numDisparities=nd, blockSize=5,
    P1=8*25, P2=32*25, disp12MaxDiff=1, uniquenessRatio=10, speckleWindowSize=100, speckleRange=2)
disp = sg.compute(g1, g2).astype(np.float32)/16.0
valid = disp > 0.5
z = np.zeros_like(disp); z[valid] = fx0*BASE/disp[valid]
print("valid %.1f%%  z median %.2f p90 %.2f" % (100*valid.mean(), np.median(z[valid]), np.percentile(z[valid],90)))
