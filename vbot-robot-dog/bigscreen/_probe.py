import sys, traceback, numpy as np, cv2, time
sys.path.insert(0, ".")
import server as S
v = S.Vision()
v.run_once = None
t0=time.time()
try:
    Lb = S.http_bytes(f"{S.DOG}/api/left.jpg"); Rb = S.http_bytes(f"{S.DOG}/api/right.jpg")
    L = cv2.imdecode(np.frombuffer(Lb,np.uint8), cv2.IMREAD_GRAYSCALE)
    R = cv2.imdecode(np.frombuffer(Rb,np.uint8), cv2.IMREAD_GRAYSCALE)
    print("shapes", L.shape, R.shape)
    H,W = L.shape; K,fx = v.calib(W)
    Lu = cv2.undistort(L,K,S.DIST); Ru = cv2.undistort(R,K,S.DIST)
    disp = v.sgbm.compute(Lu,Ru).astype(np.float32)/16.0
    d=disp; vm=(d>1.0)&(d<v.n_disp); z=np.zeros_like(d); z[vm]=fx*S.BASE_M/d[vm]
    zm=(vm)&(z>0.15)&(z<6.0)
    viz=np.zeros((H,W),np.uint8); vv=(np.clip((z-0.3)/4.7,0,1)*255).astype(np.uint8)
    viz[zm]=255-vv[zm]; color=cv2.applyColorMap(viz,cv2.COLORMAP_TURBO); color[~zm]=(18,18,18)
    print("valid", zm.mean()*100, "p50", np.median(z[zm]))
    stride=3; us,vs=np.where(zm); keep=(us%stride==0)&(vs%stride==0); us,vs=us[keep],vs[keep]
    zz=z[vs,us]; print("pts", len(us))
    X=(us.astype(np.float32)-S.CX0*(W/1920.0))*zz/fx; Y=(vs.astype(np.float32)-S.CY0*(W/1920.0))*zz/fx
    print("ok xy", X.shape, Y.shape)
except Exception:
    traceback.print_exc()
