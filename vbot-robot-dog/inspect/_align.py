import urllib.request, numpy as np, cv2, json
from scipy.spatial import cKDTree
u = lambda p: urllib.request.urlopen("http://127.0.0.1:8766/api/"+p, timeout=8).read()
st = json.loads(u("state")); pose = st["pose"]; px,py,pz,yaw = pose["x"],pose["y"],pose["z"],pose["yaw"]
L = cv2.imdecode(np.frombuffer(u("left.jpg"),np.uint8),cv2.IMREAD_COLOR); R = cv2.imdecode(np.frombuffer(u("right.jpg"),np.uint8),cv2.IMREAD_COLOR)
g1=cv2.cvtColor(L,cv2.COLOR_BGR2GRAY); g2=cv2.cvtColor(R,cv2.COLOR_BGR2GRAY)
H,W = g1.shape; s = W/1920.0
FX,FY,CX,CY,BASE = 788.193359375*s, 788.234619140625*s, 957.283996582031*s, 538.738179688*s, 0.0695
sg = cv2.StereoSGBM_create(minDisparity=0,numDisparities=64,blockSize=5,P1=200,P2=800,disp12MaxDiff=1,uniquenessRatio=10,speckleWindowSize=100,speckleRange=2)
disp = sg.compute(g1,g2).astype(np.float32)/16.0
us,vs = np.meshgrid(np.arange(0,W,3), np.arange(0,H,3))
d = disp[vs,us]; ok = d>0.5
z = np.where(ok, FX*BASE/np.maximum(d,1e-6), np.nan)
X = (us-CX)*z/FX; Y = (vs-CY)*z/FY
fwd = z + 0.098; left = -X + 0.035; up = -Y
wx = px + fwd*np.cos(yaw) - left*np.sin(yaw)
wy = py + fwd*np.sin(yaw) + left*np.cos(yaw)
wz = up + pz
P = np.stack([wx,wy,wz],-1).reshape(-1,3); P = P[np.isfinite(P).all(1)]
print("stereo pts", len(P), "z med %.2f"%np.median(P[:, :2].dot([0,0]) if False else z[np.isfinite(z)]))
lid = np.array(st["lidar"], dtype=float)[:,:3]
tree = cKDTree(P)
cands = {"A(x=fwd,y=left)":(0,1), "B(x=left,y=fwd)":(1,0)}
for name,(a,b) in cands.items():
    wf, wl = lid[:,a], lid[:,b]
    lx = px + wf*np.cos(yaw) - wl*np.sin(yaw); lyv = py + wf*np.sin(yaw) + wl*np.cos(yaw)
    Q = np.stack([lx,lyv,lid[:,2]+pz],-1); Q=Q[np.isfinite(Q).all(1)]
    dists,_ = tree.query(Q)
    print(name, "median nn %.3f p25 %.3f"%(np.median(dists), np.percentile(dists,25)))
