"""离线验证门洞检测：造一个带门洞的房间，看能不能找对。"""
import math, sys
import numpy as np
sys.path.insert(0, 'robot_dog/robot_dog')
from exit_finder import OccupancyAccum, find_doors, best_door

acc = OccupancyAccum(res=0.10, half=12.0)

def wall(x0, y0, x1, y1, step=0.05):
    n = int(math.hypot(x1-x0, y1-y0)/step) + 1
    xs = np.linspace(x0, x1, n); ys = np.linspace(y0, y1, n)
    return np.stack([xs, ys, np.full(n, 0.3)], axis=1)

pts = []
# 一个 8x6 的房间，机器人在中心
pts.append(wall(-4, -3, 4, -3))     # 下墙
pts.append(wall(-4, 3, 4, 3))       # 上墙
pts.append(wall(-4, -3, -4, 3))     # 左墙
# 右墙留一个 1.0m 宽的门洞（y 从 -0.5 到 0.5）
pts.append(wall(4, -3, 4, -0.5))
pts.append(wall(4, 0.5, 4, 3))
# 门洞后方 2m 处放一段墙（模拟走廊尽头）
pts.append(wall(6.5, -1.5, 6.5, 1.5))

P = np.concatenate(pts, axis=0)
n = acc.add_points(P)
print(f"写入 {len(P)} 个点，新增占据格 {n}")
cands = find_doors(acc, (0.0, 0.0), 0.0)
print(f"候选门洞 {len(cands)} 个：")
for c in cands[:6]:
    print(f"  x={c['x']:+.2f} y={c['y']:+.2f} 宽={c['width']:.2f}m "
          f"距离={c['dist']:.2f}m 置信={c['conf']:.2f} 命中={c['hits']}")
b = best_door(cands)
print("\n最佳门洞:", b)
exp = (4.0, 0.0)
if b:
    err = math.hypot(b['x']-exp[0], b['y']-exp[1])
    print(f"期望门位置 {exp}，误差 {err:.2f} m  → {'通过' if err < 0.6 else '偏差过大'}")
