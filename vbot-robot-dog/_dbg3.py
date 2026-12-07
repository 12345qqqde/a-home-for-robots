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

def probe(name, i, span):
    j=(i+span)%n
    s1,s2=wd[(i-1)%n], wd[j%n]
    wdavg=(s1+s2)/2
    mid=(i+span/2.0)%n
    ang=2*math.pi*mid/n
    mx,my=math.cos(ang)*wdavg, math.sin(ang)*wdavg
    tx,ty=-math.sin(ang), math.cos(ang)
    sides=[]
    for sign in (+1,-1):
        d=0.0; last=0.0
        while d<2.4:
            d+=res*0.5
            cx,cy=acc.to_cell(mx+sign*tx*d, my+sign*ty*d)
            if not(0<=cx<acc.n and 0<=cy<acc.n) or occ[cy,cx]: break
            last=d
        sides.append(last)
    print(f"{name}: 跨度={span} s1={s1:.2f} s2={s2:.2f} |s1-s2|={abs(s1-s2):.2f} "
          f"wd={wdavg:.2f} 门心=({mx:+.2f},{my:+.2f}) 两侧净空={sides} 宽={2*min(sides):.2f}")
    # 同墙判定
    half=min(sides)
    for sign in (+1,-1):
        px,py=mx+sign*tx*(half+0.25), my+sign*ty*(half+0.25)
        cx,cy=acc.to_cell(px,py)
        occp = bool(occ[cy,cx]) if (0<=cx<acc.n and 0<=cy<acc.n) else False
        rd=math.hypot(px,py)
        print(f"    侧{sign:+d} 点=({px:+.2f},{py:+.2f}) 占据={occp} 径向={rd:.2f} 差={abs(rd-wdavg):.2f}")

# 真门（0°方向）
runs=[]; i=0
while i<n:
    if not gap[i]: i+=1; continue
    j=i
    while j<n and gap[j]: j+=1
    runs.append((i,j-i)); i=j
print("所有 gap 段:")
for st,sp in runs:
    print(f"  起={st} ({st*360/n:.1f}°) 跨度={sp}")
print()
for st,sp in runs:
    if sp>=3:
        probe(f"段@{st*360/n:.0f}°", st, sp)
        print()
