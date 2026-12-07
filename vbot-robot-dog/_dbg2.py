import math, sys
import numpy as np
sys.path.insert(0,'robot_dog/robot_dog')
from exit_finder import OccupancyAccum, _dilate
def wall(x0,y0,x1,y1,step=0.05):
    n=int(math.hypot(x1-x0,y1-y0)/step)+1
    return np.stack([np.linspace(x0,x1,n),np.linspace(y0,y1,n),np.full(n,0.3)],axis=1)
acc=OccupancyAccum(res=0.10,half=12.0)
ws=[(-4,-3,4,-3),(-4,3,4,3),(-4,-3,-4,-0.5),(-4,0.5,-4,3),(4,-3,4,-0.5),(4,0.5,4,3)]
acc.add_points(np.concatenate([wall(*w) for w in ws],axis=0))
occ=_dilate(acc.occ,1); n=720; res=acc.res; mr=8.0
first=np.full(n,mr)
for i in range(n):
    a=2*math.pi*i/n; dx,dy=math.cos(a),math.sin(a)
    for s in np.arange(0.25,mr,res*0.5):
        cx,cy=acc.to_cell(dx*s,dy*s)
        if not(0<=cx<acc.n and 0<=cy<acc.n): break
        if occ[cy,cx]: first[i]=s; break
W=max(24,n//18)
wd=np.array([min(first[(i+k)%n] for k in range(-W,W+1,2)) for i in range(n)])
gap=(first-wd)>0.45
print("左门方向（180°附近）:")
for deg in [170,174,177,180,183,186,190]:
    i=int(deg/360*n); print(f"  {deg:4d}°  first={first[i]:.2f} wall_d={wd[i]:.2f} diff={first[i]-wd[i]:+.2f} gap={gap[i]}")
print("\n右门方向（0°附近）:")
for deg in [350,353,356,0,3,6,10]:
    i=int(deg%360/360*n); print(f"  {deg:4d}°  first={first[i]:.2f} wall_d={wd[i]:.2f} diff={first[i]-wd[i]:+.2f} gap={gap[i]}")
# 左门 gap 段
runs=[]; i=0
while i<n:
    if not gap[i]: i+=1; continue
    j=i
    while j<n and gap[j]: j+=1
    runs.append((i,j,i*360/n,j*360/n)); i=j
print("\ngap 段（起止射线 / 起止角度）:")
for r in runs: print(f"  {r[0]}..{r[1]}  {r[2]:.1f}°..{r[3]:.1f}°  跨度={r[1]-r[0]}")
