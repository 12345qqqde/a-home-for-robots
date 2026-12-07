import math, sys
import numpy as np
sys.path.insert(0,'robot_dog/robot_dog')
from exit_finder import OccupancyAccum, find_doors, best_door

def wall(x0,y0,x1,y1,step=0.05):
    n=int(math.hypot(x1-x0,y1-y0)/step)+1
    return np.stack([np.linspace(x0,x1,n),np.linspace(y0,y1,n),np.full(n,0.3)],axis=1)

def build(walls):
    acc=OccupancyAccum(res=0.10, half=12.0)
    acc.add_points(np.concatenate([wall(*w) for w in walls],axis=0))
    return acc

cases = [
 ("单门房间", [(-4,-3,4,-3),(-4,3,4,3),(-4,-3,-4,3),(4,-3,4,-0.5),(4,0.5,4,3),(6.5,-1.5,6.5,1.5)],
  [(4.0,0.0)]),
 ("两扇门", [(-4,-3,4,-3),(-4,3,4,3),(-4,-3,-4,-0.5),(-4,0.5,-4,3),(4,-3,4,-0.5),(4,0.5,4,3)],
  [(4.0,0.0),(-4.0,0.0)]),
 ("无门封闭房间", [(-4,-3,4,-3),(-4,3,4,3),(-4,-3,-4,3),(4,-3,4,3)], []),
 ("窄缝 0.4m（不是门）", [(-4,-3,4,-3),(-4,3,4,3),(-4,-3,-4,3),(4,-3,4,-0.2),(4,0.2,4,3)], []),
]
for name, walls, expect in cases:
    acc = build(walls)
    c = find_doors(acc,(0.0,0.0),0.0)
    print(f"\n=== {name} ===")
    print(f"  检出 {len(c)} 个:", [(d['x'],d['y'],d['width'],d['conf']) for d in c])
    ok = len(c) == len(expect)
    if expect and c:
        b = best_door(c)
        errs = [min(math.hypot(d['x']-e[0], d['y']-e[1]) for d in c) for e in expect]
        print(f"  期望 {expect}，各门误差 {[round(e,2) for e in errs]} m")
        ok = ok and max(errs) < 0.6
    print(f"  判定: {'通过' if ok else '不通过'}")
