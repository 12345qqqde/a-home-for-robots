"""URDF → MJCF 转换器（官方 VbotBaboEDU.urdf → MuJoCo 可加载模型）。

为什么需要：MuJoCo 4.x 不能把 URDF 作为 <include> 嵌进 MJCF
（会报 `Element 'link' unrecognized`），只支持 URDF 作为根文件。
但根文件方式无法在同一个模型里加地面/墙/障碍。
所以这里把 URDF 机械地翻译成等价的 MJCF 片段。

转换内容（全部来自 URDF 原始数据，不臆造）：
  连杆树 / 关节类型与轴向 / 关节限位 / effort 与 velocity
  惯性（mass + 惯量张量 + COM）/ 碰撞几何（box/cylinder/sphere）
另外为运动学控制补充：
  freejoint（base 浮动基座）+ 每个可动关节一个 position 执行器
"""
from __future__ import annotations

import math
import os
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional, Tuple


def _f(tag, key, default=0.0) -> float:
    if tag is None:
        return default
    return float(tag.get(key, default))


def _vec(tag, key, n=3, default=(0.0, 0.0, 0.0)) -> Tuple[float, ...]:
    if tag is None or tag.get(key) is None:
        return tuple(default)
    parts = [float(x) for x in tag.get(key).split()]
    while len(parts) < n:
        parts.append(0.0)
    return tuple(parts[:n])


def _rpy_to_euler(deg: Tuple[float, float, float]) -> Tuple[float, float, float]:
    """URDF rpy 是弧度（SolidWorks 导出为弧度），MJCF 用 euler（角度由 compiler.angle 决定）。"""
    return deg


def parse_urdf(path: str) -> Dict:
    root = ET.parse(path).getroot()
    links: Dict[str, Dict] = {}
    joints: List[Dict] = []

    for ln in root.findall("link"):
        name = ln.get("name")
        inertial = ln.find("inertial")
        inertial_d = None
        if inertial is not None:
            mass = _f(inertial.find("mass"), "value")
            com = _vec(inertial.find("origin"), "xyz")
            i = inertial.find("inertia")
            inertial_d = {
                "mass": mass, "pos": com,
                "ixx": _f(i, "ixx"), "ixy": _f(i, "ixy"), "ixz": _f(i, "ixz"),
                "iyy": _f(i, "iyy"), "iyz": _f(i, "iyz"), "izz": _f(i, "izz"),
            }
        geoms = []
        for c in ln.findall("collision"):
            g = c.find("geometry")
            if g is None or len(g) == 0:
                continue
            shape = list(g)[0]
            st = shape.tag
            item = {"type": st, "pos": _vec(c.find("origin"), "xyz"),
                    "rpy": _vec(c.find("origin"), "rpy")}
            if st == "box":
                item["size"] = _vec(shape, "size")
            elif st == "cylinder":
                item["radius"] = _f(shape, "radius")
                item["length"] = _f(shape, "length")
            elif st == "sphere":
                item["radius"] = _f(shape, "radius")
            else:
                continue
            geoms.append(item)
        links[name] = {"name": name, "inertial": inertial_d, "geoms": geoms}

    for jn in root.findall("joint"):
        lim = jn.find("limit")
        joints.append({
            "name": jn.get("name"),
            "type": jn.get("type", "fixed"),
            "parent": jn.find("parent").get("link"),
            "child": jn.find("child").get("link"),
            "origin": _vec(jn.find("origin"), "xyz"),
            "rpy": _vec(jn.find("origin"), "rpy"),
            "axis": _vec(jn.find("axis"), "xyz", default=(0, 0, 1)),
            "lower": _f(lim, "lower", -math.pi),
            "upper": _f(lim, "upper", math.pi),
            "effort": _f(lim, "effort", 0),
            "velocity": _f(lim, "velocity", 0),
        })

    children: Dict[str, List[Dict]] = {}
    for j in joints:
        children.setdefault(j["parent"], []).append(j)
    all_children = {j["child"] for j in joints}
    root_link = next(n for n in links if n not in all_children)
    return {"links": links, "joints": joints, "children": children,
            "root": root_link}


def _inertial_xml(link: Dict, indent: str) -> List[str]:
    it = link.get("inertial")
    if not it or it["mass"] <= 0:
        return []
    p = it["pos"]
    # 用 fullinertia 保留 URDF 的完整惯量张量（含非对角项），
    # 不能自己近似成对角，否则会出现 A+B<C 的非物理惯量被 MuJoCo 拒绝。
    return [f'{indent}<inertial pos="{p[0]:.6g} {p[1]:.6g} {p[2]:.6g}" '
            f'mass="{it["mass"]:.6g}" '
            f'fullinertia="{it["ixx"]:.6g} {it["iyy"]:.6g} {it["izz"]:.6g} '
            f'{it["ixy"]:.6g} {it["ixz"]:.6g} {it["iyz"]:.6g}"/>']


def _geoms_xml(link: Dict, indent: str) -> List[str]:
    out = []
    for i, g in enumerate(link.get("geoms") or []):
        p, r = g["pos"], g["rpy"]
        # group=2：机器人自身几何。雷达射线只查 group=1（世界），
        # 避免从头部射出时立刻打到自己（dist=0 会被当成无命中）
        # 按连杆语义上色（官方 URDF 没有任何 material，纯几何原语，
        # 不上色就是一团灰白"火柴人"）
        nm = link["name"]
        if nm == "base":
            rgba = "0.20 0.22 0.26 1"          # 机身 深灰
        elif "thigh" in nm:
            rgba = "0.09 0.09 0.11 1"          # 大腿 近黑
        elif "calf" in nm:
            rgba = "0.15 0.16 0.19 1"          # 小腿 深灰
        elif "foot" in nm:
            rgba = "0.95 0.55 0.15 1"          # 足端 橙
        elif "head" in nm:
            rgba = "0.25 0.29 0.36 1"          # 头 蓝灰
        else:
            rgba = "0.30 0.30 0.33 1"
        # contype=1 / conaffinity=0：机器人各连杆之间**不碰撞**（只与地面/障碍碰）。
        # 全部设成 1 时大腿/小腿/机身互相碰撞，一动就产生巨大接触力把模型炸开
        # （实测第 5 步脚和机身互相穿透、关节被顶到限位外 0.86rad）。
        # 腿足 RL 的标准做法就是关掉自碰撞。
        pre = (f'{indent}<geom name="{link["name"]}_c{i}" group="2" '
               f'rgba="{rgba}" contype="1" conaffinity="0" '
               f'pos="{p[0]:.6g} {p[1]:.6g} {p[2]:.6g}" '
               f'euler="{r[0]:.6g} {r[1]:.6g} {r[2]:.6g}" ')
        if g["type"] == "box":
            sx, sy, sz = g["size"]
            out.append(pre + f'type="box" size="{sx/2:.6g} {sy/2:.6g} {sz/2:.6g}"/>')
        elif g["type"] == "cylinder":
            out.append(pre + f'type="cylinder" size="{g["radius"]:.6g} {g["length"]/2:.6g}"/>')
        elif g["type"] == "sphere":
            out.append(pre + f'type="sphere" size="{g["radius"]:.6g}"/>')
    return out


def link_to_mjcf(model: Dict, name: str, indent: str,
                 joint: Optional[Dict], is_root: bool,
                 stand_pose: Dict[str, float]) -> List[str]:
    link = model["links"][name]
    out: List[str] = []

    pos = joint["origin"] if joint else (0, 0, 0)
    rpy = joint["rpy"] if joint else (0, 0, 0)
    attrs = f'name="{name}"'
    if is_root:
        # base 高度由外部给（世界里的初始位置）
        attrs += f' pos="0 0 {stand_pose.get("_base_z", 0.40):.4g}"'
    else:
        attrs += (f' pos="{pos[0]:.6g} {pos[1]:.6g} {pos[2]:.6g}"'
                  f' euler="{rpy[0]:.6g} {rpy[1]:.6g} {rpy[2]:.6g}"')
    out.append(f"{indent}<body {attrs}>")

    # 关节
    if is_root:
        out.append(f"{indent}  <freejoint name=\"base_free\"/>")
    elif joint is not None and joint["type"] != "fixed":
        ax = joint["axis"]
        out.append(
            f'{indent}  <joint name="{joint["name"]}" type="hinge" '
            f'axis="{ax[0]:.6g} {ax[1]:.6g} {ax[2]:.6g}" '
            f'range="{joint["lower"]:.6g} {joint["upper"]:.6g}" '
            f'actuatorfrcrange="{-(joint["effort"] or 20):.6g} {(joint["effort"] or 20):.6g}"/>')

    out.extend(_inertial_xml(link, indent + "  "))
    geoms = _geoms_xml(link, indent + "  ")
    if not geoms and link.get("inertial"):
        # 没有碰撞体的连杆给个极小几何，避免 MuJoCo 报无 geom body
        out.append(f'{indent}  <geom size="0.001" rgba="0 0 0 0" contype="0" conaffinity="0"/>')
    out.extend(geoms)

    for ch in model["children"].get(name, []):
        out.extend(link_to_mjcf(model, ch["child"], indent + "  ", ch,
                               False, stand_pose))
    out.append(f"{indent}</body>")
    return out


def build_fragment(urdf_path: str, base_z: float = 0.40,
                   indent: str = "    ") -> str:
    """只输出 <body> 树，供 world.xml 的 <include> 使用。

    MuJoCo 的 <include> 只能嵌 body 片段：
    包含 <compiler>/<option>/<actuator> 会报 `unrecognized element`。
    """
    model = parse_urdf(urdf_path)
    sp = {"_base_z": base_z}
    return "\n".join(link_to_mjcf(model, model["root"], indent, None, True, sp))


def actuator_xml(urdf_path: str, indent: str = "  ") -> str:
    """生成 position 执行器片段（放在 world.xml 顶层）。"""
    model = parse_urdf(urdf_path)
    out = [f"{indent}<actuator>"]
    for j in model["joints"]:
        if j["type"] == "fixed":
            continue
        fmax = j["effort"] or 20.0
        out.append(f'{indent}  <position name="act_{j["name"]}" joint="{j["name"]}" '
                   f'kp="40" kv="2" forcerange="{-(fmax):.6g} {fmax:.6g}"/>')
    out.append(f"{indent}</actuator>")
    return "\n".join(out)


def build_mjcf(urdf_path: str, base_z: float = 0.40,
               stand_pose: Optional[Dict[str, float]] = None) -> str:
    model = parse_urdf(urdf_path)
    sp = dict(stand_pose or {})
    sp["_base_z"] = base_z

    lines: List[str] = []
    lines.append('<mujoco model="vbot_robot_mjcf">')
    lines.append('  <compiler angle="radian" autolimits="true"/>')
    lines.append('  <option timestep="0.002" integrator="implicitfast"/>')
    lines.append("  <worldbody>")
    lines.extend(link_to_mjcf(model, model["root"], "    ", None, True, sp))
    lines.append("  </worldbody>")

    # 位置执行器：每个 hinge 一个，控制站立/转向
    lines.append("  <actuator>")
    for j in model["joints"]:
        if j["type"] == "fixed":
            continue
        fmax = j["effort"] or 20.0
        lines.append(
            f'    <position name="act_{j["name"]}" joint="{j["name"]}" '
            f'kp="40" kv="2" forcerange="{-(fmax):.6g} {fmax:.6g}"/>')
    lines.append("  </actuator>")
    lines.append("</mujoco>")
    return "\n".join(lines)


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--urdf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--base-z", type=float, default=0.40)
    ap.add_argument("--fragment", action="store_true", help="只输出 body 片段")
    ap.add_argument("--actuators", action="store_true", help="只输出执行器片段")
    a = ap.parse_args()

    if a.fragment:
        xml = build_fragment(a.urdf, base_z=a.base_z)
    elif a.actuators:
        xml = actuator_xml(a.urdf)
    else:
        xml = build_mjcf(a.urdf, base_z=a.base_z)
    with open(a.out, "w", encoding="utf-8") as fh:
        fh.write(xml)
    print(f"写出 {a.out}（{len(xml)} 字节）")
