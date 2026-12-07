r"""metis_sim —— 虚拟环境快速搭建 + 虚拟狗扫描仿真（Metis QUBO 规划）

运行：  py -3 metis_sim/server.py        （默认 http://127.0.0.1:8899/）
"""

from .planning import plan as make_plan
from .world import World, OccupancyGrid
