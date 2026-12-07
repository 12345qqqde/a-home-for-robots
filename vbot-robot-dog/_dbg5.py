import math, sys
import numpy as np
sys.path.insert(0,'robot_dog/robot_dog')
from exit_finder import OccupancyAccum, find_doors
def wall(x0,y0,x1,y1,step=0.05):
    n=int(math.hypot(x1-x0,y1-y0)/step)+1
    return np.stack([np.linspace(x0,x1,n),np.linspace(y0,y1,n),np.full(n,0.3)],axis=1)
acc=OccupancyAccum(res=0.10,half=12.0)
ws=[(-4,-3,4,-3),(-4,3,4,3),(-4,-3,-4,-0.5),(-4,0.5,-4,3),(4,-3,4,-0.5),(4,0.5,4,3)]
acc.add_points(np.concatenate([wall(*w) for w in ws],axis=0))
print("=== 两扇门场景，逐段诊断 ===")
c=find_doors(acc,(0.0,0.0),0.0,debug=True)
print("\n最终检出:", [(d['x'],d['y'],d['width'],d['conf']) for d in c])
