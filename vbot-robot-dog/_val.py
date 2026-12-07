import numpy as np, cv2
def rd(p):
    return cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_COLOR)
L = rd(r"D:\视觉抓取\_bs_l.jpg"); R = rd(r"D:\视觉抓取\_bs_r.jpg")
print("shape", L.shape, R.shape)
K0 = np.array([[788.193359375,0,957.283996582031],[0,788.234619140625,538.738159179688],[0,0,1]], np.float64)
D = np.array([0.669363796711,0.034548588097,-0.000091960901,-0.000039125898,
              -0.001657722634,1.045942544937,0.180312380195,-0.003936416935], np.float64)
H,W = L.shape[:2]; s = W/1920.0
K = K0.copy(); K[0,0]*=s; K[1,1]*=s; K[0,2]*=s; K[1,2]*=s
Lu = cv2.undistort(L, K, D); Ru = cv2.undistort(R, K, D)
g = cv2.cvtColor(Lu, cv2.COLOR_BGR2GRAY); gr = cv2.cvtColor(Ru, cv2.COLOR_BGR2GRAY)
for nd,bs in ((128,5),(96,5),(64,5)):
    m = cv2.StereoSGBM_create(minDisparity=0,numDisparities=nd,blockSize=bs,
        P1=8*bs*bs,P2=32*bs*bs,disp12MaxDiff=1,uniquenessRatio=10,
        speckleWindowSize=100,speckleRange=2,mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY)
    disp = m.compute(g,gr).astype(np.float32)/16.0
    B=0.0695; fx=K[0,0]; z=fx*B/np.maximum(disp,1e-3)
    ok=(disp>1)&(z>0.15)&(z<6)
    print(f"nd={nd} bs={bs} valid={100*ok.mean():.1f}% p50={np.median(z[ok]):.2f}m p90={np.percentile(z[ok],90):.2f}m pts={int(ok.sum())}")
