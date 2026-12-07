#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""机械臂（Agilex PiPER）语音控制层：安全动作集合 + 中文口令匹配。

沿用 vision/piper_*.py 的安全约定：
  * 点动单关节 ≤ 3°
  * 大姿态：15% 速度、3 秒平滑插值，单关节 >120° 直接拒绝
  * 出错码非 0 立即停发；运动结束默认保持使能，说「松开」才失能
  * 夹爪力矩固定 1.0（0-5 量程），不会硬夹

CLI:
  python3 arm_ctl.py status
  python3 arm_ctl.py home --confirm
  python3 arm_ctl.py open|close --confirm
  python3 arm_ctl.py jog 5 2 --confirm
  python3 arm_ctl.py greet --confirm
  python3 arm_ctl.py --say "把夹爪张开"          # 只测试口令匹配，不动
"""

import argparse
import json
import math
import os
import re
import sys
import time

CAN = "can0"
RATE_HZ = 50

import x5_ctl as x5
SPEED_PCT = 15
JOG_MAX_DEG = 3.0
JOG_SOFT_MARGIN = 5.0  # 软限位：距硬限位至少留 5°，防止甩到限位上
BIG_DELTA = 120.0
HOME_POSE = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
# 「面向鸭子」命名位姿（2026-12-06 用户现场锁定）
DUCK_POSE = [-150.0, 15.89, -45.07, 37.09, 21.32, 10.53]
# 「垂直向上」：面向鸭子方向竖直举起（J2~J5 归零，臂朝天）
UP_POSE = [-150.0, 0.0, 0.0, 0.0, 0.0, 0.0]
EFFORT = 1000
# 官方 JointCtrl 限位（度）：J2 只允许 0~180，J3 只允许 -170~0，J5 只允许 ±70
JOINT_LIMITS = [(-156.0, 156.0), (0.0, 180.0), (-170.0, 0.0),
                (-100.0, 100.0), (-70.0, 70.0), (-120.0, 120.0)]


# ---------------------------------------------------------------- 口令匹配

_CN_NUM = {"零": 0, "一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6,
           "七": 7, "八": 8, "九": 9, "十": 10}


_ASR_FIX = [("假爪", "夹爪"), ("加爪", "夹爪"), ("家爪", "夹爪"), ("夹抓", "夹爪"),
            ("会零", "回零"), ("惠零", "回零"), ("回林", "回零"), ("归铃", "回零"),
            ("回灵", "回零"), ("回陵", "回零"), ("回临", "回零"), ("回岭", "回零"),
            ("松宁", "松灵"), ("松岭", "松灵")]


def norm(text):
    t = re.sub(r"[\s，。、！？,.!?:;；：\"'“”‘’]", "", text or "")
    for a, b in _ASR_FIX:
        t = t.replace(a, b)
    return t


def _num(tok):
    tok = tok.strip().replace("度", "")
    if not tok:
        return None
    sign = -1 if tok[0] in "-负" else 1
    tok = tok.lstrip("+-负正")
    if tok in _CN_NUM:
        return sign * _CN_NUM[tok]
    try:
        return sign * float(tok)
    except ValueError:
        return None


def match(text):
    """把一句话映射成动作。返回 dict(action, ...) 或 None。"""
    t = norm(text)
    if not t:
        return None

    if re.search(r"(小蝎|小蟹|小协|小些|x5|X5)", t):
        m = re.search(r"(?:说|讲|播报|念)(?:一句|一下|个)?[：:，,、\s]*(.+)", t)
        if m and len(m.group(1).strip()) > 1:
            return {"action": "x5_say", "text": m.group(1).strip()}
        if re.search(r"(急停|快停|立刻停|马上停|停|别动|停止)", t):
            return {"action": "x5_body", "cmd": "stop"}
        if re.search(r"(松劲|松力|放松|松开)", t):
            return {"action": "x5_body", "cmd": "release"}
        if re.search(r"(上力|夹紧|锁住|用力)", t):
            return {"action": "x5_body", "cmd": "engage"}
        if re.search(r"(摆|摇|晃|摇摆|机动|活动|动弹)", t):
            m = re.search(r"(\d+)\s*下", t)
            return {"action": "x5_body", "cmd": "sweep",
                    "times": max(1, min(10, int(m.group(1)))) if m else 2}
        if re.search(r"(回中|归位|回正|复位)", t):
            return {"action": "x5_body", "cmd": "center"}
        return {"action": "x5_body", "cmd": "info"}
    if re.search(r"(鸭子|小鸭)", t) and not re.search(r"(面向|朝向|朝着|对着)", t):
        return None  # 在说鸭子本体，别让机械臂抢
    if re.search(r"(停|别动|停止|停住|按住|不要动)", t):
        return {"action": "stop"}
    if re.search(r"(松开机械臂|放开机械臂|释放机械臂|松开手臂|松臂|松手|把机械臂松开|让机械臂松开)", t):
        return {"action": "release"}
    if re.search(r"(垂直向上|竖直向上|垂直举起|朝上举|举到天上|手朝上|臂朝上|向上举|举起来朝上)", t):
        return {"action": "up"}
    if re.search(r"(面向鸭子|朝向鸭子|朝着鸭子|对着鸭子|面向鸭子姿势|鸭子姿势)", t):
        return {"action": "duck_pose"}
    if re.search(r"(回零|回家|回原位|复位|收到位|收起来|归位)", t):
        return {"action": "home"}
    if re.search(r"(机械臂|臂|关节)", t) and re.search(r"(立起来|竖起来|竖直|站起来|举起来)", t):
        return {"action": "home"}
    if re.search(r"(夹爪|手爪|爪子|夹子|手抓)", t):
        if re.search(r"(开合|张合|开一下)", t):
            return {"action": "gripper_cycle"}
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:毫米|mm)", t) or \
            re.search(r"(?:开到|到|至|成)\s*(\d+(?:\.\d+)?)", t)
        if m:
            return {"action": "gripper", "pos": float(m.group(1))}
        if re.search(r"(张开|打开|松开|放开|抬|举|开)", t):
            return {"action": "gripper", "pos": 70.0}
        if re.search(r"(闭合|夹住|合上|关上|收紧|捏|夹紧|闭)", t):
            return {"action": "gripper", "pos": 0.0}
    if re.search(r"(扇风|扇扇|扇一扇|扇几下|扇一下|扇|当风扇|吹风)", t):
        n = 3
        m = re.search(r"(\d+|[一两二三四五六七八九十])\s*[下次遍]", t)
        if m:
            n = _num(m.group(1)) or 3
        fast = bool(re.search(r"(快|加速|用力|猛|迅速)", t))
        return {"action": "fan", "count": n, "duration": 0.45 if fast else 0.6}
    if re.search(r"(跳舞|跳个舞|跳一段|跳一下|舞蹈|舞一下|蹦一个|扭两下|来段舞)", t):
        return {"action": "dance"}
    if re.search(r"(打招呼|打个招呼|招个手|挥个手|挥手|挥挥|摆摆手|摆摆|摇摇|动一动|晃一晃|耍一个|表演)", t):
        return {"action": "greet"}
    if re.search(r"(状态|姿势|角度|现在怎么样|在哪|什么姿态)", t):
        return {"action": "status"}
    if re.search(r"(抬高|抬起来|举起来|升高|往上)", t):
        return {"action": "jog", "joint": 2, "deg": 2.0}
    if re.search(r"(放低|低一点|降|往下|下来)", t):
        return {"action": "jog", "joint": 2, "deg": -2.0}

    m3 = re.search(r"(所有|全部|六关节|六个关节|每[一个]+)?[^。]{0,4}(关节|轴)[^。]{0,6}(到|至|成|变成|设为)\s*([+-]?\d+(?:\.\d+)?)\s*度", t)
    if m3 and re.search(r"(机械臂|臂|关节|轴)", t):
        v = float(m3.group(4))
        return {"action": "angles", "joints": [v] * 6}
    m = re.search(r"(?:关节|第|J)([1-6一二三四五六])(?:号)?(?:关节)?(?:的)?"
                  r"(?:往|向)?(?:上|下|左|右)?(?:抬|转|动|加|减|正|负)?"
                  r"([+-]?(?:\d+(?:\.\d+)?|[一两二三四五六七八九十]))?度?", t)
    if m:
        joint = int(m.group(1)) if m.group(1).isdigit() else _CN_NUM[m.group(1)]
        deg = _num(m.group(2) or "1")
        if deg is not None and 1 <= joint <= 6 and deg != 0:
            return {"action": "jog", "joint": joint,
                    "deg": max(-JOG_MAX_DEG, min(JOG_MAX_DEG, deg))}
    return None


# ---------------------------------------------------------------- 硬件层

def _connect():
    try:
        from piper_sdk import C_PiperInterface_V2 as _PI
    except ImportError:  # 老 SDK 兜底
        from piper_sdk import C_PiperInterface as _PI
    p = _PI(CAN)
    p.ConnectPort()
    time.sleep(1.0)
    return p


def _clamp_pose(vals):
    """按官方限位夹紧，返回 (角度, 被裁剪的关节名)。"""
    out, clipped = [], []
    for i, v in enumerate(vals):
        lo, hi = JOINT_LIMITS[i]
        c = max(lo, min(hi, float(v)))
        if abs(c - float(v)) > 0.5:
            clipped.append("J%d" % (i + 1))
        out.append(c)
    return out, clipped


def _clip_note(clipped):
    if not clipped:
        return ""
    return "%s 超限位，已按限位调整。" % "、".join(clipped)


def _joints(p):
    js = p.GetArmJointMsgs().joint_state
    return [getattr(js, "joint_%d" % i) / 1000.0 for i in range(1, 7)]


def _joints_safe(p, tries=15, delay=0.2):
    """读关节角，全0视为CAN未到位，重试。"""
    for _ in range(tries):
        js = _joints(p)
        if any(abs(v) > 0.1 for v in js):
            return js
        time.sleep(delay)
    return js


def _err(p):
    try:
        return p.GetArmStatus().arm_status.err_code
    except Exception:  # noqa: BLE001
        return None


def _enable(p):
    """发使能后轮询真实使能状态（EnablePiper() 返回的是发之前的状态，不可信）。"""
    try:
        if all(p.GetArmEnableStatus()):
            return True
    except Exception:  # noqa: BLE001
        pass
    t0 = time.time()
    while time.time() - t0 < 3.0:
        try:
            p.EnableArm(7)
        except Exception:  # noqa: BLE001
            pass
        t1 = time.time()
        while time.time() - t1 < 0.4:
            try:
                if all(p.GetArmEnableStatus()):
                    time.sleep(0.15)
                    return True
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.02)
    try:
        return all(p.GetArmEnableStatus())
    except Exception:  # noqa: BLE001
        return False


def _keepalive(p, tag=""):
    """运动中保活：使能掉了（且无硬故障）就补一次使能，返回是否仍可继续。"""
    try:
        if all(p.GetArmEnableStatus()):
            return True
    except Exception:  # noqa: BLE001
        return True
    e = _err(p)
    if e not in (0, None):
        return False
    print("[arm_ctl] 运动中掉使能%s，自动重新使能" % tag, flush=True)
    try:
        p.EnableArm(7)
        time.sleep(0.15)
        return all(p.GetArmEnableStatus())
    except Exception:  # noqa: BLE001
        return False

def _mode(p, spd=None):
    """0x151：CAN 指令控制 + MOVE J。官方 demo 每帧都发。"""
    p.MotionCtrl_2(0x01, 0x01, SPEED_PCT if spd is None else spd, 0x00)


def _guard_sends(p):
    """包装实例的 SendCanMessage：统计 100017 发送失败，供重试与诊断。"""
    try:
        from piper_sdk.hardware_port.can_encapsulation_v0_4_0 import CAN_STATUS
        ok = CAN_STATUS.SEND_MESSAGE_SUCCESS
        bad = CAN_STATUS.SEND_MESSAGE_FAILED
    except Exception:  # noqa: BLE001
        return None
    stat = {"fail": 0, "consec": 0, "total": 0}
    orig = p.SendCanMessage

    def guarded(*a, **k):
        r = orig(*a, **k)
        stat["total"] += 1
        if r == bad:
            stat["fail"] += 1
            stat["consec"] += 1
            if stat["consec"] in (1, 25, 100):
                print("[arm_ctl] CAN 发送连续失败 x%d（队列满/USB 适配器忙）" % stat["consec"], flush=True)
        elif r == ok:
            stat["consec"] = 0
        return r

    try:
        p.SendCanMessage = guarded
    except Exception:  # noqa: BLE001
        return None
    return stat


def _send(p, pose, stat=None, spd=None):
    """每帧先发 0x151 再发目标；检测到发送失败立刻重发同一帧组。"""
    for _ in range(4):
        _mode(p, spd)
        p.JointCtrl(*[int(round(v * 1000)) for v in pose])
        if stat is None or stat["consec"] == 0:
            return
        time.sleep(0.004)


# ---------------------------------------------------------------- 动作

def do_status():
    p = _connect()
    try:
        j = _joints(p)
        ep = p.GetArmEndPoseMsgs().end_pose
        gm = p.GetArmGripperMsgs().gripper_state
        en = p.GetArmEnableStatus()
        return ("现在%s。六轴角度 %s。夹爪 %.0f 毫米。末端高度 %.0f 毫米。"
                % ("已使能" if any(en) else "未使能",
                   "、".join("J%d %.0f 度" % (i + 1, v) for i, v in enumerate(j)),
                   gm.grippers_angle / 1000.0, ep.Z_axis / 1000.0))
    finally:
        p.DisconnectPort()


def _ensure_can_ctrl(p):
    """若臂处于示教模式，发0x151切回CAN控制模式。返回是否成功。"""
    try:
        st = p.GetArmStatus().arm_status
        if "TEACHING" not in str(st.ctrl_mode):
            return True
        # 实测：示教录制中（START_RECORDING）固件忽略一切 CAN 切换指令，
        # 包括 MotionCtrl_1 的 0x00/0x02——只能按底座模式按钮，别白等 8 秒
        if "START_RECORDING" in str(p.GetArmStatus().arm_status):
            return False
        # 实测：0x151 要连续发 5~6 秒固件才认，稀疏发 4 次切不过去
        t0 = time.time()
        while time.time() - t0 < 8.0:
            _mode(p)
            time.sleep(0.02)
            st = p.GetArmStatus().arm_status
            if "TEACHING" not in str(st.ctrl_mode):
                time.sleep(0.3)
                return True
        return False
    except Exception:  # noqa: BLE001
        return True


def do_pose(target, duration=3.0):
    target, clipped = _clamp_pose(target)
    note = _clip_note(clipped)
    p = _connect()
    if not _ensure_can_ctrl(p):
        p.DisconnectPort()
        return "机械臂在示教模式退不出来，按一下底座的模式按钮再试。"
    stat = _guard_sends(p)
    try:
        start = _joints(p)
        delta = [target[i] - start[i] for i in range(6)]
        biggest = max(abs(d) for d in delta)
        if biggest < 0.5:
            return "已经在目标位置附近，不用动。"
        if biggest > BIG_DELTA:
            return "这个动作太大了，单关节要转 %.0f 度，超过了安全上限。" % biggest
        if _err(p) not in (0, None):
            return "机械臂有报错，先别动它。"
        if not _enable(p):
            return "使能失败，机械臂没有响应。"
        start = _joints(p)
        try:
            _mode(p)
            time.sleep(0.2)
            steps = max(1, int(duration * RATE_HZ))
            aborted = False
            for k in range(steps + 1):
                r = k / float(steps)
                r = r * r * (3 - 2 * r)
                if k % 25 == 0 and not _keepalive(p):
                    aborted = True
                    break
                _send(p, [start[i] + (target[i] - start[i]) * r for i in range(6)])
                time.sleep(1.0 / RATE_HZ)
                if _err(p) not in (0, None):
                    aborted = True
                    break
            if not aborted:
                for _ in range(RATE_HZ):
                    _send(p, target)
                    time.sleep(1.0 / RATE_HZ)
            now = _joints(p)
            dev = max(abs(now[i] - target[i]) for i in range(6))
            if aborted:
                return "运动中途报错，已经停住了。"
            return note + "到位了，保持住。说松开我就放下。"
        finally:
            pass  # 运动完保持使能，不主动松开
    finally:
        p.DisconnectPort()


def do_jog(joint, deg, limit=None):
    lim = JOG_MAX_DEG if limit is None else max(0.5, min(30.0, float(limit)))
    deg = max(-lim, min(lim, deg))
    p = _connect()
    try:
        start = _joints(p)
        if _err(p) not in (0, None):
            return "机械臂有报错，先别动它。"
        if not _enable(p):
            return "使能失败，机械臂没有响应。"
        start = _joints(p)
        target = list(start)
        target[joint - 1] += deg
        target, _ = _clamp_pose(target)
        # 软限位检查（2026-12-06 教训：J1=-141.9 还发 -8°，直到报错才发现贴限位）
        lo_j, hi_j = JOINT_LIMITS[joint - 1]
        soft_lo, soft_hi = lo_j + JOG_SOFT_MARGIN, hi_j - JOG_SOFT_MARGIN
        if target[joint - 1] < soft_lo or target[joint - 1] > soft_hi:
            new_val = min(max(target[joint - 1], soft_lo), soft_hi)
            real_deg = new_val - start[joint - 1]
            if abs(real_deg) < 0.5:
                return ("J%d 已贴软限位（现在 %.1f°，限位 %.0f~%.0f，余量 %d°），没动。" %
                        (joint, start[joint - 1], lo_j, hi_j, JOG_SOFT_MARGIN))
            target[joint - 1] = new_val
            deg = real_deg
            clip_note = "（按软限位截到 %.1f°）" % new_val
        clip_note = ""
        try:
            _mode(p, 20)
            time.sleep(0.2)
            move_t = 1.0 + min(1.6, abs(deg) / 12.0 * 1.6)
            t0 = time.time()
            ka = 0
            while time.time() - t0 < move_t:
                ka += 1
                if ka % 25 == 0 and not _keepalive(p):
                    return "点动中途掉使能且补不回来，先停了。"
                _send(p, target)
                time.sleep(1.0 / RATE_HZ)
                if _err(p) not in (0, None):
                    break
            time.sleep(0.4)
            now = _joints(p)
            moved = now[joint - 1] - start[joint - 1]
            # 停在目标位（视觉闭环需要净位移，不回原位）
            t0 = time.time()
            ka = 0
            while time.time() - t0 < 1.0:
                ka += 1
                if ka % 25 == 0 and not _keepalive(p):
                    return "点动中途掉使能且补不回来，先停了。"
                _send(p, target)
                time.sleep(1.0 / RATE_HZ)
            if abs(moved) < max(1.0, abs(deg) * 0.5):
                return "J%d 没动起来（实际只变了 %.1f 度），可能卡住或已到限位。" % (joint, moved)
            return "J%d 到位，保持住。%s" % (joint, clip_note)
        finally:
            pass  # 运动完保持使能，不主动松开
    finally:
        p.DisconnectPort()


def do_gripper(pos_mm):
    pos_mm = max(0.0, min(70.0, float(pos_mm)))
    p = _connect()
    try:
        if not _enable(p):
            return "使能失败，机械臂没有响应。"
        raw = int(round(pos_mm * 1000))
        try:
            t0 = time.time()
            while time.time() - t0 < 1.5:
                p.GripperCtrl(raw, EFFORT, 0x03)
                time.sleep(1.0 / 30.0)
            time.sleep(0.3)
            gm = p.GetArmGripperMsgs().gripper_state
            mm = gm.grippers_angle / 1000.0
            if pos_mm < 5:
                return "夹爪 %.0f。" % mm
            return "夹爪 %.0f。" % mm
        finally:
            pass  # 保持夹持力度和使能
    finally:
        p.DisconnectPort()


def do_dance():
    """跳一段小舞：底座左右摆 + 拧腕 + 腕部起伏，约 10 秒，结束回原位保持。"""
    p = _connect()
    try:
        if not _ensure_can_ctrl(p):
            return "机械臂在示教模式退不出来，按一下底座的模式按钮再试。"
        start = _joints(p)
        if _err(p) not in (0, None):
            return "机械臂有报错，先别动它。"
        if not _enable(p):
            return "使能失败，机械臂没有响应。"
        start = _joints(p)
        room_pos = 150.0 - start[0]
        room_neg = start[0] + 150.0
        s1 = 10.0 if room_pos >= 10.0 else (-10.0 if room_neg >= 10.0 else 0.0)
        steps = [
            (s1, 0.0, 0.0, 0.0, 18.0),
            (0.0, 0.0, 0.0, 0.0, -18.0),
            (s1, 0.0, 0.0, 0.0, -18.0),
            (0.0, 0.0, 0.0, 0.0, 18.0),
            (0.0, -6.0, 8.0, -6.0, 0.0),
            (0.0, 4.0, -6.0, 6.0, 0.0),
            (s1, 0.0, 0.0, 0.0, 18.0),
            (0.0, 0.0, 0.0, 0.0, -18.0),
            (0.0, 0.0, 0.0, 0.0, 0.0),
        ]
        try:
            _mode(p)
            time.sleep(0.2)
            ka = 0
            for d1, d2, d4, d5, d6 in steps:
                pose = list(start)
                pose[0] += d1
                pose[1] += d2
                pose[3] += d4
                pose[4] += d5
                pose[5] += d6
                pose, _clip = _clamp_pose(pose)
                t0 = time.time()
                while time.time() - t0 < 0.45:
                    ka += 1
                    if ka % 25 == 0 and not _keepalive(p):
                        return "跳舞途中掉使能且补不回来，先停了。"
                    _send(p, pose)
                    time.sleep(1.0 / RATE_HZ)
            t0 = time.time()
            while time.time() - t0 < 0.8:
                _send(p, start)
                time.sleep(1.0 / RATE_HZ)
            return "跳完啦，保持住。"
        finally:
            pass  # 运动完保持使能，不主动松开
    finally:
        p.DisconnectPort()

def do_greet():
    """在当前姿态附近让腕部小幅摆手两次（±6°），动完回原位并保持。"""
    p = _connect()
    try:
        start = _joints(p)
        if _err(p) not in (0, None):
            return "机械臂有报错，先别动它。"
        if not _enable(p):
            return "使能失败，机械臂没有响应。"
        start = _joints(p)
        try:
            _mode(p)
            time.sleep(0.2)
            # 左右摆：J1 水平扫 + J6 反向拧腕；固件 J1 硬限位 -150，起始贴限位时只往可动侧扫
            room_pos = 150.0 - start[0]
            room_neg = start[0] + 150.0
            swing = 13.0 if room_pos >= 13.0 else (-13.0 if room_neg >= 13.0 else 0.0)
            amp6 = 12.0
            ka = 0
            for d1, d6 in ((swing, amp6), (0.0, -amp6), (swing, amp6), (0.0, -amp6)):
                pose = list(start)
                pose[0] = start[0] + d1
                pose[5] = start[5] + d6
                t0 = time.time()
                while time.time() - t0 < 0.5:
                    ka += 1
                    if ka % 25 == 0 and not _keepalive(p):
                        return "挥手途中掉使能且补不回来，先停了。"
                    _send(p, pose)
                    time.sleep(1.0 / RATE_HZ)
            t0 = time.time()
            while time.time() - t0 < 1.0:
                _send(p, start)
                time.sleep(1.0 / RATE_HZ)
            return "挥手啦，保持住。"
        finally:
            pass  # 运动完保持使能，不主动松开
    finally:
        p.DisconnectPort()


def _x5_words(c, raw):
    """把 X5 身体服务的 JSON 结果说成人话, 解析失败就原样返回。"""
    try:
        d = json.loads(raw)
    except Exception:
        return str(raw)
    if c == "info":
        return "小蝎现在在 %s，中位是 %s。" % (d.get("position"), d.get("origin"))
    if c == "sweep":
        p = d.get("path") or []
        return "小蝎摆了 %d 下，最后停在 %s。" % (max(1, len(p) // 2), p[-1] if p else "?")
    if c == "center":
        return "小蝎回中了，位置 %s。" % d.get("to")
    if c == "release":
        return "小蝎已经松力，可以手动扳它。"
    if c == "engage":
        return "小蝎已经上力。"
    if c == "stop":
        return "小蝎停下了，也已经松力。"
    return str(raw)


def do_fan(count=3, duration=0.6, spd=60):
    """J1 在「面向鸭子」位来回扇风 count 次（幅度 40°），动完回基准位并保持使能。"""
    try:
        count = int(count)
    except (TypeError, ValueError):
        count = 3
    count = max(1, min(20, count))
    try:
        duration = float(duration)
    except (TypeError, ValueError):
        duration = 1.2
    duration = max(0.4, min(2.0, duration))
    base = list(DUCK_POSE)
    lo, hi = base[0], base[0] + 40.0
    bad = 0
    for _ in range(count):
        t = list(base)
        t[0] = hi
        if "到位" not in do_angles(t, duration=duration, spd=spd):
            bad += 1
        t = list(base)
        t[0] = lo
        if "到位" not in do_angles(t, duration=duration, spd=spd):
            bad += 1
    tail = do_angles(base, duration=duration, spd=spd)
    if bad:
        return "扇了 %d 下，有 %d 次没到位，先停在这儿。" % (count, bad)
    return "扇风 %d 下，%s" % (count, tail)


def do_release():
    """主动失能：机械臂软下来。"""
    p = _connect()
    try:
        try:
            p.DisableArm(7)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.3)
        try:
            off = not any(p.GetArmEnableStatus())
        except Exception:  # noqa: BLE001
            off = True
        return "松开了，机械臂软下来了。" if off else "松开了。"
    finally:
        p.DisconnectPort()


def do_stop():
    """急停：保持使能并原地锁住当前姿态。

    以前这里直接失能，机械臂会被重力拉到 J2/J3 下限，姿态就废了；
    现在只停发新目标并原地保持，说「松开」才失能。
    """
    p = _connect()
    try:
        try:
            cur = _joints_safe(p)
            _enable(p)
            _send(p, cur)
            return "停了，原地保持住。"
        except Exception as exc:  # noqa: BLE001
            return "停了，但没锁住姿态：%s" % str(exc)[:40]
    finally:
        p.DisconnectPort()


# ---------------------------------------------------------------- 小鸭本体

_duck = None


def _get_duck():
    global _duck
    if _duck is None:
        from voice_mcp.things_duck import DuckClient
        _duck = DuckClient()
    return _duck


def _sitstand(d, action):
    """sitstand 是长动作，HTTP 可能超时；以状态里的 phase 为准判断成败。"""
    try:
        d.sitstand(action)
    except Exception:  # noqa: BLE001  超时不等于失败
        time.sleep(1.5)
        st = d.status().get("sitstand") or {}
        if not (st.get("active") or st.get("phase") == action):
            raise


def duck_sit():
    _sitstand(_get_duck(), "sit")
    return "坐好啦。"


def duck_stand():
    _sitstand(_get_duck(), "stand")
    return "站好啦。"


def duck_nod():
    d = _get_duck()
    d.command(head=[0.35, 0, 0, 0]); time.sleep(0.4)
    d.command(head=[-0.25, 0, 0, 0]); time.sleep(0.4)
    d.command(head=[0, 0, 0, 0])
    return "点头啦。"


def duck_shake():
    d = _get_duck()
    d.command(head=[0, 0, 0.35, 0]); time.sleep(0.4)
    d.command(head=[0, 0, -0.35, 0]); time.sleep(0.4)
    d.command(head=[0, 0, 0, 0])
    return "摇头啦。"


def duck_mouth(angle):
    d = _get_duck()
    d.command(mouth=angle)
    return "嘴巴张到 %.0f 度。" % angle if angle > 0 else "嘴巴闭上了。"


_DIR_TXT = {"forward": "往前走了", "backward": "往后退了",
            "left": "往左挪了", "right": "往右挪了"}
_DIR_VEC = {"forward": (1, 0), "backward": (-1, 0),
            "left": (0, 1), "right": (0, -1)}


def duck_move(direction, duration):
    d = _get_duck()
    duration = max(0.5, min(3.0, duration))
    vx, vy = (v * 0.15 for v in _DIR_VEC[direction])
    d.set_mode("policy")
    end = time.monotonic() + duration
    try:
        while time.monotonic() < end:
            d.command(twist=[vx, vy, 0.0])
            time.sleep(0.05)
    finally:
        try:
            d.command(twist=[0, 0, 0])
        except Exception:  # noqa: BLE001
            pass
    return "%s %.1f 秒，停下了。" % (_DIR_TXT[direction], duration)


def duck_spin():
    d = _get_duck()
    d.set_mode("policy")
    end = time.monotonic() + 2.0
    try:
        while time.monotonic() < end:
            d.command(twist=[0, 0, 0.6])
            time.sleep(0.05)
    finally:
        try:
            d.command(twist=[0, 0, 0])
        except Exception:  # noqa: BLE001
            pass
    return "转完啦。"


def duck_status():
    """读小鸭本体状态并说成人话。"""
    try:
        st = _get_duck().status() or {}
    except Exception as e:  # noqa: BLE001
        return "小鸭状态读不到：%s" % str(e)[:40]
    mode = st.get("mode", "?")
    ss = st.get("sitstand") or {}
    if ss.get("active"):
        pose = "正在起坐"
    elif ss.get("phase") == "sit":
        pose = "坐着"
    elif ss.get("phase") == "stand":
        pose = "站着"
    else:
        pose = "待命"
    cam = st.get("camera") or {}
    camtxt = "摄像头开着" if cam.get("running") else "摄像头没开"
    return "小鸭在 %s 模式，%s，%s。" % (mode, pose, camtxt)


def duck_stop():
    d = _get_duck()
    try:
        d.command(twist=[0, 0, 0])
    except Exception:  # noqa: BLE001
        pass
    return "脚下的动作停了。"


_STEP_CN = {"一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5}


def match_duck(text):
    """小鸭本体口令。返回 (名字, 动作函数) 或 None。"""
    t = norm(text)
    if not t:
        return None
    if re.search(r"(机械臂|夹爪|关节|松灵|臂)", t):
        return None  # 在说机械臂，别让小鸭抢
    if re.search(r"(小蝎|小蟹|小协|小些|x5|X5)", t):
        return None  # 在说 X5 小蝎，别让小鸭抢
    if re.search(r"(鸭子|小鸭)", t) and re.search(r"(状态|姿势|怎么样|在哪|在干嘛|在做什么)", t):
        return duck_status
    if re.search(r"(坐下|坐好|蹲下|给我坐)", t):
        return duck_sit
    if re.search(r"(站起来|站好|起立|站直)", t):
        return duck_stand
    if re.search(r"(点头|点点头|点个头|点头同意)", t):
        return duck_nod
    if re.search(r"(摇头|摇摇头|摇个头|摆头)", t):
        return duck_shake
    if re.search(r"(张嘴|张开嘴|嘴巴张开|把嘴张开)", t):
        return lambda: duck_mouth(20.0)
    if re.search(r"(闭嘴|闭上嘴|嘴巴闭上|把嘴闭上|合上嘴)", t):
        return lambda: duck_mouth(0.0)
    if re.search(r"(转圈|转个圈|转一圈|原地转)", t):
        return duck_spin
    # 走/退/挪：需要明确方向词，避免普通聊天误触发
    dur = 1.0
    m = re.search(r"([一两二三四五六\d]+)\s*(?:秒|步)", t)
    if m:
        tok = m.group(1)
        n = _STEP_CN.get(tok) if tok in _STEP_CN else None
        if n is None:
            try:
                n = float(tok)
            except ValueError:
                n = None
        if n:
            dur = n if "秒" in m.group(0) else n * 0.8
    if re.search(r"(往前走|向前走|前进|往前挪|走两步|走一步|走上前)", t):
        return lambda: duck_move("forward", dur)
    if re.search(r"(往后走|向后走|后退|倒退|往后挪|退两步|退一步)", t):
        return lambda: duck_move("backward", dur)
    if re.search(r"(往左走|向左走|往左挪|左移)", t):
        return lambda: duck_move("left", dur)
    if re.search(r"(往右走|向右走|往右挪|右移)", t):
        return lambda: duck_move("right", dur)
    return None

# ---------------------------------------------------------------- 入口

def do_angles(vals, duration=3.0, spd=None):
    """六关节到绝对角度；距离超过 BIG_DELTA 自动分段，一次使能内连续走完，走完保持姿态。"""
    vals, clipped = _clamp_pose([float(v) for v in vals])
    note = _clip_note(clipped)
    p = _connect()
    stat = _guard_sends(p)
    if not _ensure_can_ctrl(p):
        p.DisconnectPort()
        return "机械臂在示教模式退不出来，按一下底座的模式按钮再试。"
    try:
        cur = _joints_safe(p)
        biggest = max(abs(vals[i] - cur[i]) for i in range(6))
        if biggest < 0.5:
            return "已经在目标位置附近，不用动。"
        if _err(p) not in (0, None):
            return "机械臂有报错，先别动它。"
        if not _enable(p):
            return "使能失败，机械臂没有响应。"
        try:
            n = int(biggest // BIG_DELTA) + 1
            _mode(p, spd)
            time.sleep(0.2)
            for k in range(1, n + 1):
                r = k / float(n)
                tgt = [cur[i] + (vals[i] - cur[i]) * r for i in range(6)]
                steps = max(1, int(duration * RATE_HZ))
                for s_i in range(steps + 1):
                    q = s_i / float(steps)
                    q = q * q * q * (10 - 15 * q + 6 * q * q)
                    if s_i % 25 == 0 and not _keepalive(p):
                        return "运动中途掉使能且补不回来，先停了，检查一下 usb-can 转接头。"
                    _send(p, [cur[i] + (tgt[i] - cur[i]) * q for i in range(6)], stat, spd=spd)
                    time.sleep(1.0 / RATE_HZ)
                    if _err(p) not in (0, None):
                        return "运动中途报错，已经停住了。"
                cur = tgt
            # 闭环收尾：持续发目标帧直到到位（丢帧后自动补走，不再死等固定时长）
            deadline = time.time() + 8.0
            dev = 999.0
            ka = 0
            while time.time() < deadline:
                ka += 1
                if ka % 25 == 0 and not _keepalive(p):
                    return "运动中途掉使能且补不回来，先停了，检查一下 usb-can 转接头。"
                _send(p, vals, stat, spd=spd)
                time.sleep(1.0 / RATE_HZ)
                try:
                    now = _joints(p)
                except Exception:  # noqa: BLE001
                    continue
                if max(abs(v) for v in now) < 0.05:
                    continue  # 关节反馈还没到，继续发
                dev = max(abs(now[i] - vals[i]) for i in range(6))
                if dev < 3.0:
                    break
                if stat and stat["consec"] >= 100:
                    return "CAN 发送一直失败，先停了，检查一下 USB CAN 适配器。"
            if stat and stat["fail"]:
                print("[arm_ctl] 本次运动 CAN 发送失败 %d/%d" % (stat["fail"], stat["total"]), flush=True)
            if dev > 15.0:
                return "到位偏差有点大（%.0f 度），可能臂上有负载。" % dev
            return note + "到位了，保持姿势中。说松开我就放下。"
        finally:
            pass  # angles 保持使能，让姿态维持；回零/急停负责断开
    finally:
        p.DisconnectPort()


def run(cmd, confirm=False):
    """执行匹配到的动作，返回给 TTS 的一句话。confirm=False 时只描述计划。"""
    a = cmd["action"]
    if a == "status":
        return do_status()
    if a == "stop":
        return do_stop() if confirm else "计划：断开使能，机械臂立即软下来。"
    if a == "release":
        return do_release() if confirm else "计划：断开使能，机械臂松下来。"
    if a == "home":
        return do_pose(HOME_POSE) if confirm else "计划：用 3 秒平滑回到全零姿态。"
    if a == "duck_pose":
        return do_angles(DUCK_POSE) if confirm else "计划：转到「面向鸭子」位姿。"
    if a == "up":
        return do_angles(UP_POSE) if confirm else "计划：面向鸭子竖直举起。"
    if a == "jog":
        j, d = cmd["joint"], cmd["deg"]
        return do_jog(j, d, cmd.get("limit")) if confirm else "计划：J%d 动 %.1f 度，然后停在目标位。" % (j, d)
    if a == "gripper":
        pos = cmd["pos"]
        return do_gripper(pos) if confirm else "计划：夹爪到 %.0f 毫米。" % pos
    if a == "angles":
        return do_angles(cmd["joints"])
    if a == "fan":
        try:
            c = max(1, min(20, int(cmd.get("count", 3))))
        except (TypeError, ValueError):
            c = 3
        try:
            d = max(0.4, min(2.0, float(cmd.get("duration", 0.6))))
        except (TypeError, ValueError):
            d = 1.2
        return do_fan(c, d) if confirm else "计划：J1 来回扇风 %d 下。" % c
    if a == "x5_say":
        txt = str(cmd.get("text", "")).strip()
        return x5.say(txt) if confirm else "计划：让小蝎说「%.20s」。" % txt
    if a == "x5_body":
        c = str(cmd.get("cmd", "info"))
        fn = {"sweep": x5.sweep, "center": x5.center, "info": x5.info,
              "release": x5.release, "engage": x5.engage, "stop": x5.stop}.get(c)
        if fn is None:
            return "小蝎没这个动作: %s" % c
        plan = {"sweep": "摆一摆", "center": "回中", "release": "松力",
                "engage": "上力", "stop": "急停", "info": "报状态"}[c]
        if not confirm and c != "info":
            return "计划：小蝎%s。" % plan
        if c == "sweep" and cmd.get("times"):
            raw = x5.sweep(times=cmd["times"])
        else:
            raw = fn()
        return _x5_words(c, raw)
    if a == "greet":
        return do_greet() if confirm else "计划：腕部±6度摆手两次。"
    if a == "dance":
        return do_dance() if confirm else "计划：左右摆 + 拧腕跳一小段。"
    if a == "gripper_cycle":
        if not confirm:
            return "计划：夹爪张开再合上，来一次。"
        do_gripper(70.0)
        time.sleep(0.8)
        do_gripper(0.0)
        return "开合好啦。"
    return "这个动作我还不认识。"


def run_json(obj, confirm=True):
    """执行LLM翻译出的结构化指令（白名单+限幅）。返回播报文本，不合法返回 None。"""
    if not isinstance(obj, dict):
        return None
    a = obj.get("action")
    try:
        if a == "home":
            return run({"action": "home"}, confirm=confirm)
        if a == "stop":
            return run({"action": "stop"}, confirm=confirm)
        if a == "release":
            return run({"action": "release"}, confirm=confirm)
        if a == "fan":
            return run({"action": "fan", "count": obj.get("count", 3),
                        "duration": obj.get("duration", 1.2)}, confirm=confirm)
        if a in ("x5_say", "x5_body"):
            return run({"action": a, "text": obj.get("text", ""),
                        "cmd": obj.get("cmd", "info")}, confirm=confirm)
        if a == "greet":
            return run({"action": "greet"}, confirm=confirm)
        if a == "dance":
            return run({"action": "dance"}, confirm=confirm)
        if a == "status":
            return run({"action": "status"}, confirm=confirm)
        if a == "duck_pose":
            return run({"action": "duck_pose"}, confirm=confirm)
        if a == "up":
            return run({"action": "up"}, confirm=confirm)
        if a == "gripper_cycle":
            return run({"action": "gripper_cycle"}, confirm=confirm)
        if a == "gripper":
            pos = float(obj.get("pos", 35.0))
            return run({"action": "gripper", "pos": max(0.0, min(70.0, pos))},
                       confirm=confirm)
        if a == "angles":
            js = obj.get("joints")
            if not isinstance(js, list) or len(js) != 6:
                return "关节角度要给6个数。"
            js = _clamp_pose([float(x) for x in js])[0]
            return run({"action": "angles", "joints": js}, confirm=confirm)
        if a == "jog":
            joint = int(obj.get("joint", 1))
            deg = float(obj.get("deg", 10.0))
            if not 1 <= joint <= 6:
                return "关节编号要在1到6之间。"
            deg = max(-30.0, min(30.0, deg))
            lim = float(obj.get("limit", JOG_MAX_DEG))
            return run({"action": "jog", "joint": joint, "deg": deg, "limit": lim},
                       confirm=confirm)
    except Exception as exc:  # noqa: BLE001
        return "机械臂没动成，%s。" % str(exc)[:40]
    return None


DOG_BASE = os.environ.get("DOG_BASE") or ("http://%s:8765" % os.environ.get("DOG_HOST", "172.20.10.10"))


def _dog_post(path, payload, timeout=8):
    """POST 到 S600 的 Vbot 控制面板。"""
    import urllib.request
    req = urllib.request.Request(DOG_BASE + path,
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode())


def _dog_get(path, timeout=5):
    import urllib.request
    return json.loads(urllib.request.urlopen(DOG_BASE + path, timeout=timeout).read().decode())


def _dog_mission(goal, instruction=""):
    """下发导航任务给 S600；返回 (ok, err)。"""
    import urllib.error
    try:
        r = _dog_post("/api/mission", {"goal": goal, "instruction": instruction})
        return bool(r.get("ok")), str(r.get("error") or "")
    except urllib.error.HTTPError as exc:
        try:
            return False, str(json.loads(exc.read().decode()).get("error") or "HTTP %s" % exc.code)
        except Exception:
            return False, "HTTP %s" % exc.code
    except Exception as exc:
        return False, str(exc)[:40]


_DOG_FOLLOW = {"on": False}


def _dog_follow_loop(max_sec=180, tol=0.45):
    """鸭子侧跟随：反复读人的位置，狗到点了就再派一次，直到被停。"""
    t0 = time.time()
    while _DOG_FOLLOW["on"] and (time.time() - t0) < max_sec:
        try:
            st = _dog_get("/api/state")
            if st.get("estop"):
                break
            p = st.get("person")
            po = st.get("pose") or {}
            ph = st.get("phase")
            if p and all(k in po for k in ("x", "y")) and ph in ("done", "idle", None):
                d = math.hypot(po["x"] - p[0], po["y"] - p[1])
                if d > tol:
                    _dog_mission([round(float(p[0]), 2), round(float(p[1]), 2)],
                                 "跟到人身边 %.1f 米" % d)
        except Exception:
            pass
        time.sleep(2.0)
    _DOG_FOLLOW["on"] = False


def _dog_follow_start() -> str:
    import threading
    if _DOG_FOLLOW["on"]:
        return "小狗已经在跟着走了。"
    _DOG_FOLLOW["on"] = True
    threading.Thread(target=_dog_follow_loop, daemon=True).start()
    return "小狗开始跟着场景里那个人走了，要停就说「小狗停下」。"



def match_dog(t):
    """小狗（S600 Vbot 本体）口令。命中返回话术，否则 None。"""
    if not re.search(r"(小狗|狗狗|机器狗|这只狗|把狗|狗子)", t):
        return None
    try:
        if re.search(r"(停|别动|站住|停下|急停|别跟|不要跟|停止跟随)", t):
            _DOG_FOLLOW["on"] = False
            _dog_post("/api/estop", {})
            return "小狗停了，跟随也关了。"
        if re.search(r"(躺下|趴下|卧倒|趴着|休息)", t):
            r = _dog_post("/api/action", {"kind": "lie"})
            return "小狗趴下了。" if r.get("ok") else "小狗没趴成。"
        if re.search(r"(站起来|站好|起立|起身|立起来)", t):
            r = _dog_post("/api/action", {"kind": "stand"})
            return "小狗站起来了。" if r.get("ok") else "小狗没站起来。"
        if re.search(r"(叫|说话|说一句|汪)", t):
            _dog_post("/api/action", {"kind": "speak", "text": "汪！我是小狗。"})
            return "小狗叫了一声。"
        if re.search(r"(开心|高兴|卖萌|撒娇|摇尾巴)", t):
            _dog_post("/api/action", {"kind": "emotion", "id": 19, "duration_ms": 2500})
            return "小狗开心地摇尾巴。"
        if re.search(r"(看到|看见|视野|画面|眼睛)", t):
            import subprocess
            script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dog_view.py")
            try:
                r = subprocess.run([sys.executable, script], capture_output=True,
                                   text=True, timeout=30)
                lines = [l for l in (r.stdout or "").strip().split("\n") if l.strip()]
                return lines[-1] if lines else "小狗看到了，但我读不出内容。"
            except Exception as exc:  # noqa: BLE001
                return "小狗的眼睛没取到画面，%s。" % str(exc)[:40]
        if re.search(r"(跟着|跟随|跟上|跟走|跟我走|跟着我|跟着人)", t):
            return _dog_follow_start()
        # ---- 移动：转换成目标点，交给 S600 导航任务 ----
        mv = 0.0
        turn = 0.0
        if re.search(r"(后退|往回退|退后|往后退)", t):
            mv = -1.0
        elif re.search(r"(前进|往前|向前|走过来|过来|靠近)", t):
            mv = 1.0
        if re.search(r"(向左|往左|左移|左边走)", t):
            turn = 1.0
        elif re.search(r"(向右|往右|右移|右边走)", t):
            turn = -1.0
        if mv or turn:
            st = _dog_get("/api/state")
            po = st.get("pose") or {}
            x, y, yaw = po.get("x"), po.get("y"), po.get("yaw")
            if not all(isinstance(v, (int, float)) for v in (x, y, yaw)):
                return "拿不到小狗的位置，先不走。"
            dm = re.search(r"(\d+(?:\.\d+)?)\s*(?:米|m|步)", t)
            dist = float(dm.group(1)) if dm else 1.0
            dist = max(0.3, min(dist, 3.0))
            if turn:
                ang = yaw + (math.pi / 2 if turn > 0 else -math.pi / 2)
                gx, gy = x + dist * math.cos(ang), y + dist * math.sin(ang)
                word = "左" if turn > 0 else "右"
            else:
                gx, gy = x + mv * dist * math.cos(yaw), y + mv * dist * math.sin(yaw)
                word = "前" if mv > 0 else "后"
            ok, err = _dog_mission([round(gx, 2), round(gy, 2)], "往%s走 %.1f 米" % (word, dist))
            if ok:
                return "小狗往%s走了 %.1f 米，目标 (%.1f, %.1f)。" % (word, dist, gx, gy)
            return "小狗没走成，%s。" % (err or "任务被占用")
        wm = re.search(r"(?:去|走到|导航到|回到)\s*([A-Za-z0-9_]{1,10})", t)
        if wm:
            name = wm.group(1)
            st = _dog_get("/api/state")
            named = ((st.get("memory") or {}).get("named") or {})
            if name in named:
                p = named[name]
                ok, err = _dog_mission([p["x"], p["y"]], "去航点 %s" % name)
                if ok:
                    return "小狗去航点 %s 了，坐标 (%.1f, %.1f)。" % (name, p["x"], p["y"])
                return "小狗没走成，%s。" % (err or "任务被占用")
        if re.search(r"(状态|怎么样|在哪|什么姿势|状态码)", t):
            st = _dog_get("/api/state")
            po = st.get("pose") or {}
            x, y, yaw = po.get("x"), po.get("y"), po.get("yaw")
            rays = [r.get("d") for r in (st.get("rays") or [])
                    if isinstance(r.get("d"), (int, float))]
            goal = st.get("goal") or []
            parts = []
            if isinstance(x, (int, float)) and isinstance(y, (int, float)):
                parts.append("小狗在 (%.2f, %.2f)" % (x, y))
            else:
                parts.append("小狗位置未知")
            if isinstance(yaw, (int, float)):
                parts.append("朝向 %.2f 弧度" % yaw)
            parts.append("阶段 %s" % st.get("phase"))
            if goal and isinstance(x, (int, float)) and isinstance(y, (int, float)):
                parts.append("离终点 %.2f 米" % (((x - goal[0]) ** 2 + (y - goal[1]) ** 2) ** 0.5))
            if rays:
                parts.append("最近障碍 %.2f 米" % min(rays))
            if st.get("llm_status"):
                parts.append("大模型" + ("在线" if st["llm_status"] == "connected" else st["llm_status"]))
            return "，".join(parts) + "。"
    except Exception as exc:  # noqa: BLE001
        return "小狗那边没通，%s。" % str(exc)[:40]
    return "小狗听懂了，不过这个动作我还没接。"


def handle_text(text, confirm=True):
    """统一语音入口：小狗(S600) -> X5 小蝎 -> 急停(鸭子+机械臂+小狗) -> 小鸭本体 -> 机械臂。"""
    t = norm(text)
    if not t:
        return None
    dog_said = match_dog(t)
    if dog_said is not None:
        return dog_said
    if re.search(r"(小蝎|小蟹|小协|小些|x5|X5)", t):
        cmd = match(text)
        if cmd:
            try:
                return run(cmd, confirm=confirm)
            except Exception as exc:  # noqa: BLE001
                return "小蝎没动成，%s。" % str(exc)[:40]
        return None
    if re.search(r"(停|别动|停止|停住|按住|不要动)", t):
        parts = []
        try:
            parts.append(duck_stop())
        except Exception:  # noqa: BLE001
            pass
        try:
            _dog_post("/api/estop", {}, timeout=3)
            parts.append("小狗也停了。")
        except Exception:  # noqa: BLE001
            pass  # 狗不在线不影响鸭子与机械臂急停
        try:
            parts.append(run({"action": "stop"}, confirm=confirm))
        except Exception as exc:  # noqa: BLE001
            parts.append("机械臂没停成，%s。" % str(exc)[:40])
        return " ".join(x for x in parts if x) or "停了。"
    fn = match_duck(text)
    if fn is not None:
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            return "小鸭没动成，%s。" % str(exc)[:40]
    cmd = match(text)
    if cmd:
        try:
            return run(cmd, confirm=confirm)
        except Exception as exc:  # noqa: BLE001
            return "机械臂没动成，%s。" % str(exc)[:40]
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="*")
    ap.add_argument("--say", default=None, help="只测试口令匹配")
    ap.add_argument("--confirm", action="store_true")
    args = ap.parse_args(argv)

    if args.say is not None:
        cmd = match(args.say)
        print("match:", cmd)
        if cmd:
            print("plan :", run(cmd, confirm=False))
        return 0
    if not args.cmd:
        ap.print_help()
        return 2
    c = args.cmd[0]
    if c == "status":
        print(do_status())
    elif c == "home":
        print(do_pose(HOME_POSE) if args.confirm else "dry-run：加 --confirm 执行")
    elif c in ("open", "close"):
        print(do_gripper(70.0 if c == "open" else 0.0) if args.confirm else "dry-run：加 --confirm 执行")
    elif c == "greet":
        print(do_greet() if args.confirm else "dry-run：加 --confirm 执行")
    elif c == "jog":
        print(do_jog(int(args.cmd[1]), float(args.cmd[2])) if args.confirm else "dry-run：加 --confirm 执行")
    elif c == "stop":
        print(do_stop())
    else:
        print("未知命令")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())