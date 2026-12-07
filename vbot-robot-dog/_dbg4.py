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
start=0
while start<n and gap[start]: start+=1
print(f"环形起点 start={start} ({start*360/n:.1f}°)\n")
seen=set()
for off in range(n):
    i=(start+off)%n
    if not gap[i] or i in seen: continue
    span=0
    while span<n and gap[(i+span)%n]:
        seen.add((i+span)%n); span+=1
    j=(i+span)%n
    if span<3: continue
    s1,s2=wd[(i-1)%n], wd[j%n]
    verdict = "拒绝(|s1-s2|>0.5)" if abs(s1-s2)>0.5 else "进入候选"
    print(f"段 起={i}({i*360/n:.1f}°) 跨度={span} s1={s1:.2f} s2={s2:.2f} "
          f"|差|={abs(s1-s2):.2f} → {verdict}")
