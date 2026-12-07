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
wx = px + fwd*np.cos(yaw) - left*np.sin(yaw); wy = py + fwd*np.sin(yaw) + left*np.cos(yaw); wz = up + pz
P = np.stack([wx,wy,wz],-1).reshape(-1,3); P = P[np.isfinite(P).all(1)]
tree = cKDTree(P)
lid = np.array(st["lidar"], dtype=float)[:,:3]
rng = np.random.default_rng(0); idx = rng.choice(len(lid), min(200,len(lid)), replace=False)
best=None
for sx in (1,-1):
  for sy in (1,-1):
    for dyaw in np.deg2rad(np.arange(0,360,15)):
      for dz in (-0.2,0,0.2,0.4):
        wf = sx*lid[idx,0]; wl = sy*lid[idx,1]
        yw = yaw+dyaw
        lx = px + wf*np.cos(yw) - wl*np.sin(yw); lyv = py + wf*np.sin(yw) + wl*np.cos(yw)
        Q = np.stack([lx,lyv,lid[idx,2]+dz+pz],-1)
        ms = np.median(tree.query(Q)[0])
        if best is None or ms<best[1]: best=((sx,sy,round(np.rad2deg(dyaw)),dz),ms)
print("best", best)
# reference: lidar within state maybe already world? print lidar world spread if treated as world
print("lidar raw spread", lid.min(0), lid.max(0))
