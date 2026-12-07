import urllib.request, numpy as np, cv2, traceback
u = lambda p: urllib.request.urlopen("http://127.0.0.1:8766/api/"+p, timeout=8).read()
L = cv2.imdecode(np.frombuffer(u("left.jpg"),np.uint8),cv2.IMREAD_COLOR)
R = cv2.imdecode(np.frombuffer(u("right.jpg"),np.uint8),cv2.IMREAD_COLOR)
try:
    g1=cv2.cvtColor(L,cv2.COLOR_BGR2GRAY); g2=cv2.cvtColor(R,cv2.COLOR_BGR2GRAY)
    H,W=g1.shape; sc=W/1920.0
    FX0,FY0,CX0,CY0=788.193359375,788.234619140625,957.283996582031,538.738179688
    fx,fy,cx,cy=FX0*sc,FY0*sc,CX0*sc,CY0*sc
    sg=cv2.StereoSGBM_create(minDisparity=0,numDisparities=64,blockSize=5,P1=200,P2=800,disp12MaxDiff=1,uniquenessRatio=10,speckleWindowSize=100,speckleRange=2)
    disp=sg.compute(g1,g2).astype(np.float32)/16.0
    step=2
    us,vs=np.meshgrid(np.arange(0,W,step),np.arange(0,H,step))
    d=disp[vs,us]; ok=d>0.5
    z=np.where(ok, fx*0.0695/np.maximum(d,1e-6), np.nan)
    Xc=(us-cx)*z/fx; Yc=(vs-cy)*z/fy
    fwd=z+0.098; left=-Xc+0.035; up=-Yc
    px,py,pz,yaw=0,0,0,0; c,s=1,0
    wx=px+fwd*c-left*s; wy=py+fwd*s+left*c; wz=up+pz
    m = ok & np.isfinite(wx) & (z>0.22) & (z<7.0) & (wz>-1.2) & (wz<2.8)
    print("m shape", m.shape, "count", m.sum())
    pts=np.stack([wx[m],wy[m],wz[m]],1).astype(np.float32)
    print("pts", pts.shape)
    rgb=cv2.cvtColor(L,cv2.COLOR_BGR2RGB)[vs[m],us[m]].astype(np.uint8)
    print("rgb", rgb.shape)
    d8=np.zeros_like(z,dtype=np.uint8)
    d8=np.clip((np.where(np.isnan(z),0,z)-0.2)/(6.0-0.2)*255,0,255).astype(np.uint8)
    col=cv2.applyColorMap(d8,cv2.COLORMAP_TURBO)
    print("col", col.shape)
    col[~np.isfinite(z)]=(30,30,30)
    okbuf,png=cv2.imencode(".png",col)
    print("png bytes", len(png))
except Exception:
    traceback.print_exc()
