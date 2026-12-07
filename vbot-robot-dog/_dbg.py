import math, sys
import numpy as np
sys.path.insert(0,'robot_dog/robot_dog')
from exit_finder import OccupancyAccum, _dilate

acc = OccupancyAccum(res=0.10, half=12.0)
def wall(x0,y0,x1,y1,step=0.05):
    n=int(math.hypot(x1-x0,y1-y0)/step)+1
    return np.stack([np.linspace(x0,x1,n), np.linspace(y0,y1,n), np.full(n,0.3)],axis=1)
pts=[wall(-4,-3,4,-3),wall(-4,3,4,3),wall(-4,-3,-4,3),
     wall(4,-3,4,-0.5),wall(4,0.5,4,3),wall(6.5,-1.5,6.5,1.5)]
acc.add_points(np.concatenate(pts,axis=0))
occ=_dilate(acc.occ,1)
n=720; max_range=8.0; res=acc.res
first=np.full(n,max_range)
for i in range(n):
    ang=2*math.pi*i/n; dx,dy=math.cos(ang),math.sin(ang)
    for s in np.arange(0.25,max_range,res*0.5):
        cx,cy=acc.to_cell(dx*s,dy*s)
        if not(0<=cx<acc.n and 0<=cy<acc.n): break
        if occ[cy,cx]: first[i]=s; break
print("角度(°)  首达距离  (门在 ±7.1°)")
for deg in [-12,-9,-7,-5,-3,0,3,5,7,9,12]:
    i=int((deg%360)/360*n)
    print(f"  {deg:+4d}   {first[i]:.2f}")
W=max(24,n//18)
wd=np.array([min(first[(i+k)%n] for k in range(-W,W+1,2)) for i in range(n)])
print(f"\n窗口 W={W} 射线 ({W*360/n:.0f}°)")
for deg in [-12,-9,-7,-5,-3,0,3,5,7,9,12]:
    i=int((deg%360)/360*n)
    print(f"  {deg:+4d}   first={first[i]:.2f}  wall_d={wd[i]:.2f}  diff={first[i]-wd[i]:+.2f}")
