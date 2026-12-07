"""参数化仿真世界生成器：给定障碍布局，生成 MuJoCo world.xml。

机器人本体用官方 URDF 转换出的 vbot_body.xml（内联），质量/惯量/碰撞体不变。
场景由 Python 描述，便于批量跑实验和做分析。
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
BODY_XML = os.path.join(HERE, "model", "vbot_body.xml")
ACT_XML = os.path.join(HERE, "model", "vbot_actuators.xml")

COLORS = {
    "box": "0.78 0.5 0.28 1",
    "pillar": "0.34 0.56 0.78 1",
    "wall": "0.72 0.72 0.75 1",
    "floor": "0.45 0.47 0.5 1",
    "person": "0.24 0.62 0.92 1",
}


@dataclass
class Obstacle:
    kind: str                 # box | pillar
    x: float
    y: float
    sx: float                 # box: 半长；pillar: 半径
    sy: float = 0.0           # box: 半宽
    h: float = 0.25           # 半高 / pillar 半高

    def xml(self, name: str) -> str:
        if self.kind == "box":
            return (f'    <geom name="{name}" group="1" type="box" '
                    f'pos="{self.x} {self.y} {self.h}" '
                    f'size="{self.sx} {self.sy} {self.h}" rgba="{COLORS["box"]}"/>')
        return (f'    <geom name="{name}" group="1" type="cylinder" '
                f'pos="{self.x} {self.y} {self.h}" '
                f'size="{self.sx} {self.h}" rgba="{COLORS["pillar"]}"/>')


@dataclass
class WorldSpec:
    name: str
    w: float = 6.0            # 房间 x 方向尺寸
    h: float = 6.0            # 房间 y 方向尺寸
    obstacles: List[Obstacle] = field(default_factory=list)
    start: Tuple[float, float, float] = (-2.0, -1.5, 0.0)
    goal: Tuple[float, float] = (2.2, 1.8)
    person: Optional[Tuple[float, float]] = None

    def build_xml(self, base_z: float = 0.32) -> str:
        with open(BODY_XML, encoding="utf-8") as fh:
            body = fh.read().rstrip()
        with open(ACT_XML, encoding="utf-8") as fh:
            act = fh.read().rstrip()
        # 机器人本体初始位置由 SDK 写入 qpos，这里给一个默认高度
        body = body.replace(f'<body name="base" pos="0 0 {base_z}">',
                            '<body name="base" pos="0 0 0.32">')

        hx, hy = self.w / 2, self.h / 2
        walls = [
            f'    <geom name="wall_xp" group="1" type="box" pos="{hx} 0 0.6" '
            f'size="0.05 {hy} 0.6" rgba="{COLORS["wall"]}"/>',
            f'    <geom name="wall_xn" group="1" type="box" pos="{-hx} 0 0.6" '
            f'size="0.05 {hy} 0.6" rgba="{COLORS["wall"]}"/>',
            f'    <geom name="wall_yp" group="1" type="box" pos="0 {hy} 0.6" '
            f'size="{hx} 0.05 0.6" rgba="{COLORS["wall"]}"/>',
            f'    <geom name="wall_yn" group="1" type="box" pos="0 {-hy} 0.6" '
            f'size="{hx} 0.05 0.6" rgba="{COLORS["wall"]}"/>',
        ]
        obs = [o.xml(f"obs{i}") for i, o in enumerate(self.obstacles)]

        person = ""
        if self.person:
            px, py = self.person
            person = (
                f'    <body name="person" pos="{px} {py} 0.0">\n'
                f'      <freejoint name="person_free"/>\n'
                f'      <geom name="person_body" group="1" type="capsule" '
                f'fromto="0 0 0.35 0 0 1.65" size="0.22" '
                f'rgba="{COLORS["person"]}"/>\n'
                f'    </body>'
            )

        return f"""<?xml version="1.0" encoding="utf-8" ?>
<!-- 由 world_builder.py 生成：场景 {self.name} -->
<mujoco model="vbot_{self.name}">
  <compiler angle="radian" autolimits="true"/>
  <option timestep="0.002" integrator="implicitfast" gravity="0 0 -9.81"/>
  <visual>
    <global offwidth="1280" offheight="720"/>
    <quality shadowsize="2048"/>
  </visual>
  <statistic center="0 0 0.3" extent="3.0"/>

  <worldbody>
    <light name="sun" pos="1.5 -1.5 4.5" dir="-0.25 0.25 -1" diffuse="0.75 0.75 0.75"/>
    <light name="fill" pos="-2.5 2.5 3.0" dir="0.5 -0.5 -1" diffuse="0.28 0.28 0.32"/>

    <geom name="floor" group="1" type="plane" size="12 12 0.05" rgba="{COLORS['floor']}"/>

{chr(10).join(walls)}
{chr(10).join(obs)}
{person}

    <!-- 双目相机：挂在头部朝前（机载真实视角）。
         必须放在这唯一的 worldbody 里，MJCF 不允许第二个 worldbody -->
    <camera name="eye_left" pos="0.16 0.045 0.14" xyaxes="0 -1 0 0 0 1" fovy="58"/>
    <camera name="eye_right" pos="0.16 -0.045 0.14" xyaxes="0 -1 0 0 0 1" fovy="58"/>

    <!-- 官方 Vbot 模型（URDF 机械转换，内联） -->
{body}
  </worldbody>

{act}
</mujoco>
"""


# ==================== 场景库 ====================
SCENARIOS: Dict[str, WorldSpec] = {
    # 空房间：只验证直线
    "empty": WorldSpec("empty", 6.0, 6.0, [], (-2.0, -2.0, 0.0), (2.0, 2.0)),

    # 三个障碍的普通房间
    "room": WorldSpec("room", 6.0, 6.0, [
        Obstacle("box", 1.30, 0.0, 0.20, 0.55),
        Obstacle("box", 2.10, 1.10, 0.22, 0.22),
        Obstacle("pillar", -1.60, -1.20, 0.10, 0.0, 0.45),
        Obstacle("pillar", 0.60, 2.10, 0.10, 0.0, 0.45),
    ], (-2.5, -2.2, 0.0), (2.4, 2.1), person=(1.8, -1.2)),

    # 走廊：两侧夹墙，留 1.4m 通道（机器人 0.4m + 两侧 0.3m 安全距）
    "corridor": WorldSpec("corridor", 7.0, 3.0, [
        Obstacle("box", 0.0, 1.15, 1.5, 0.30),
        Obstacle("box", 0.0, -1.15, 1.5, 0.30),
        Obstacle("box", 2.2, 0.55, 0.20, 0.25),
    ], (-3.0, 0.0, 0.0), (3.0, -0.2)),

    # 密集杂物：障碍间距 ≥1.2m
    "clutter": WorldSpec("clutter", 6.0, 6.0, [
        Obstacle("box", -0.9, 1.1, 0.22, 0.22),
        Obstacle("box", 0.7, -0.8, 0.24, 0.18),
        Obstacle("pillar", -0.2, -2.0, 0.11, 0.0, 0.45),
        Obstacle("pillar", 1.6, 1.9, 0.11, 0.0, 0.45),
    ], (-2.5, -2.3, 0.0), (2.5, 2.3)),

    # 蛇形：三道错位墙，缺口 1.5m，必须 S 弯
    "slalom": WorldSpec("slalom", 7.0, 4.0, [
        Obstacle("box", -1.4, 0.85, 0.10, 1.00),
        Obstacle("box", 0.0, -0.85, 0.10, 1.00),
        Obstacle("box", 1.4, 0.85, 0.10, 1.00),
    ], (-3.0, 0.0, 0.0), (3.0, 0.0)),

    # 迷宫：两道墙各留缺口，路径必须绕
    "maze": WorldSpec("maze", 6.0, 6.0, [
        Obstacle("box", -0.6, 1.0, 0.08, 1.9),
        Obstacle("box", 0.6, -1.0, 0.08, 1.9),
    ], (-2.3, 2.3, 0.0), (2.3, -2.3)),
}


def check_solvable(spec: WorldSpec, inflate: float = 0.34,
                   res: float = 0.06) -> Tuple[bool, str]:
    """设计期检查：用真值几何确认场景存在合法通道。

    这不是运行时逻辑（运行时只用雷达），而是防止"场景本身无解"
    被误判成导航失败——之前 clutter 就是障碍太密、0.30 余量下无路可走。
    """
    import numpy as np

    half = max(spec.w, spec.h) / 2 + 0.2
    n = int(2 * half / res)
    occ = np.zeros((n, n), dtype=bool)

    def mark_box(x, y, sx, sy, r):
        k = int(np.ceil(r / res))
        c0 = int((x - sx - r + half) / res)
        c1 = int((x + sx + r + half) / res)
        r0 = int((y - sy - r + half) / res)
        r1 = int((y + sy + r + half) / res)
        occ[max(0, r0):min(n, r1 + 1), max(0, c0):min(n, c1 + 1)] = True

    # 房间边界
    mark_box(0, spec.h / 2, spec.w / 2, 0.05, inflate)
    mark_box(0, -spec.h / 2, spec.w / 2, 0.05, inflate)
    mark_box(spec.w / 2, 0, 0.05, spec.h / 2, inflate)
    mark_box(-spec.w / 2, 0, 0.05, spec.h / 2, inflate)
    for o in spec.obstacles:
        if o.kind == "box":
            mark_box(o.x, o.y, o.sx, o.sy, inflate)
        else:
            mark_box(o.x, o.y, o.sx, o.sx, inflate)
    if spec.person:
        mark_box(spec.person[0], spec.person[1], 0.22, 0.22, inflate)

    def cell(x, y):
        return int((y + half) / res), int((x + half) / res)

    sr, sc = cell(spec.start[0], spec.start[1])
    gr, gc = cell(spec.goal[0], spec.goal[1])
    if occ[sr, sc] or occ[gr, gc]:
        return False, "起点或目标落在膨胀带内"

    from collections import deque
    seen = {(sr, sc)}
    q = deque([(sr, sc)])
    while q:
        r, c = q.popleft()
        if (r, c) == (gr, gc):
            return True, "ok"
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            rr, cc = r + dr, c + dc
            if 0 <= rr < n and 0 <= cc < n and not occ[rr, cc] and (rr, cc) not in seen:
                seen.add((rr, cc))
                q.append((rr, cc))
    return False, "膨胀后无连通路径"


def write_world(name: str, out_dir: str) -> Tuple[str, WorldSpec]:
    spec = SCENARIOS[name]
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"world_{name}.xml")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(spec.build_xml())
    return path, spec
