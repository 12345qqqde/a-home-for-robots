#!/usr/bin/env python3
"""小蝎的身体控制服务 (跑在 X5 上), 支持一条总线上串联的多个飞特舵机.

电脑那边的对话 agent 通过 TCP 发一行 JSON 过来, 这里转成舵机动作.
端口 9101. 一次连接可以发多行, 每行一个命令, 每行回一个 JSON 结果.

命令:
  {"cmd": "info"}                                           读每个舵机的位置 + 在线/缺失报告
  {"cmd": "rescan"}                                         重新扫一遍总线 (中途接上舵机不用重启)
  {"cmd": "sweep", "span": 120, "times": 2, "speed": 600}   所有舵机一起左右摆 (span 是摆幅格数)
  {"cmd": "center"}                                         全部回中间
  {"cmd": "move", "pos": 2048}                              所有舵机转到同一位置
  {"cmd": "pose", "poses": {"1": 2100, "2": 1900}}          每个舵机各自到指定位置
  {"cmd": "torque", "on": false}                            松力/上力 (松力后可以用手扳)
  {"cmd": "stop"}                                           立刻停并松力

身体上有几个舵机 (EXPECT_IDS):
  默认按 6 个算, ID 1..6. 启动时把"期望"和"实际应答"对比, 缺了哪几个会打日志,
  info 里也带 expect / online / missing, 所以上层能区分"接了 6 个"和"只认到 3 个".
  改数量:  python3 body_server.py --expect 6        (6 个, ID 1..6)
           python3 body_server.py --expect 1-4      (4 个, ID 1..4)
           python3 body_server.py --expect 0        (不检查, 扫到几个算几个)

安全: 每个舵机的活动范围限制在"上电位置 ±SPAN_LIMIT"内, 避免扯线或撞机械限位.
"""
import argparse
import json
import socket
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import feetech  # noqa: E402

PORT = 9101
SPAN_LIMIT = 200           # 相对上电位置最多转多少格 (200 * 0.088 ≈ 18 度)
RELEASE_AFTER = 4.0        # 动完几秒后自动松力
SCAN_IDS = range(0, 21)
EXPECT_IDS = tuple(range(1, 7))   # 身上装几个舵机: 默认 6 个, ID 1..6

bus = None
lock = threading.Lock()
last_move = [0.0]
servos = []                # 在线舵机 ID
origin = {}                # 每个舵机上电时的位置


def log(msg):
    print(time.strftime('%H:%M:%S'), msg, flush=True)


def parse_expect(s):
    """把 --expect 的写法变成 ID 元组.

    "6" / "1-6"  → (1,2,3,4,5,6)      从 1 开始的 n 个
    "1,3,5"      → (1,3,5)            显式列 ID
    "0" / ""     → ()                 不检查
    """
    s = (s or '').strip()
    if not s or s == '0':
        return ()
    if ',' in s:
        return tuple(int(x) for x in s.split(',') if x.strip())
    if '-' in s:
        a, b = s.split('-', 1)
        return tuple(range(int(a), int(b) + 1))
    return tuple(range(1, int(s) + 1))


def missing():
    """期望有、但总线上没应答的 ID."""
    return [i for i in EXPECT_IDS if i not in servos]


def report(found):
    """打一行"期望 vs 实际", 缺舵机时给出最常见的原因."""
    if not EXPECT_IDS:
        log('在线 %d 个舵机 %s (未设期望数量)' % (len(found), found))
        return
    miss = missing()
    log('期望 %d 个舵机 ID %s | 在线 %d 个 %s | %s' % (
        len(EXPECT_IDS), list(EXPECT_IDS), len(found), found,
        '缺 ID %s' % miss if miss else '全部就位'))
    if not found:
        log('总线上一个都没应答: 舵机还没接, 或 12 V 电源没给 (X5 不给舵机供电)')
    elif len(found) == 1:
        log('只认到 1 个: 串联舵机出厂 ID 全是 1, 撞号时整条总线只会应一个. '
            '先逐个接上、用 feetech.py setid 改成 %s 再一起接.' % list(EXPECT_IDS))


def discover():
    """扫一遍总线, 找出所有在线的舵机, 并记下它们的位置."""
    found = [sid for sid in SCAN_IDS if bus.ping(sid)]
    origins = {}
    for sid in found:
        p = bus.position(sid)
        origins[sid] = p if p is not None else 2048
    servos[:] = found
    origin.clear()
    origin.update(origins)
    return found


def ensure():
    if not servos:
        discover()
    return servos


def clamp(sid, pos):
    o = origin.get(sid, 2048)
    return int(max(o - SPAN_LIMIT, min(o + SPAN_LIMIT, pos)))


def snapshot():
    return [{'id': sid, 'pos': bus.position(sid)} for sid in servos]


def do(cmd):
    name = (cmd.get('cmd') or '').lower()
    with lock:
        ids = ensure()
        if name == 'info':
            return dict(ok=True, count=len(ids), expect=len(EXPECT_IDS),
                        online=list(ids), missing=missing(),
                        servos=snapshot(), origin=origin)

        if name == 'rescan':
            found = discover()
            report(found)
            return dict(ok=True, count=len(found), expect=len(EXPECT_IDS),
                        online=list(found), missing=missing())

        if name == 'stop':
            bus.sync_torque(ids, False)
            return dict(ok=True, stopped=True, count=len(ids))

        if name == 'torque':
            on = bool(cmd.get('on', True))
            n = bus.sync_torque(ids, on)
            return dict(ok=True, torque=on, count=n)

        if not ids:
            return dict(ok=False, error='no servo on bus')

        if name == 'center':
            goals = {sid: origin.get(sid, 2048) for sid in ids}
            bus.sync_move(goals, speed=500)
            last_move[0] = time.monotonic()
            return dict(ok=True, count=len(ids), to=goals)

        if name == 'move':
            pos = int(cmd.get('pos', 2048))
            goals = {sid: clamp(sid, pos) for sid in ids}
            bus.sync_move(goals, speed=int(cmd.get('speed', 600)))
            last_move[0] = time.monotonic()
            return dict(ok=True, count=len(ids), to=goals)

        if name == 'pose':
            want = cmd.get('poses') or {}
            goals = {}
            for sid in ids:
                v = want.get(str(sid), want.get(sid))
                if v is not None:
                    goals[sid] = clamp(sid, int(v))
            if not goals:
                return dict(ok=False, error='poses 里没有在线舵机')
            bus.sync_move(goals, speed=int(cmd.get('speed', 600)))
            last_move[0] = time.monotonic()
            return dict(ok=True, to=goals)

        if name == 'sweep':
            span = min(int(cmd.get('span', 120)), SPAN_LIMIT)
            times = max(1, min(int(cmd.get('times', 2)), 5))
            speed = int(cmd.get('speed', 700))
            start = {sid: origin.get(sid, 2048) for sid in ids}
            steps = 0
            for _ in range(times):
                for sign in (1, -1):
                    goals = {sid: clamp(sid, start[sid] + sign * span) for sid in ids}
                    bus.sync_move(goals, speed=speed)
                    time.sleep(0.35)
                    steps += 1
            bus.sync_move(start, speed=speed)
            last_move[0] = time.monotonic()
            return dict(ok=True, count=len(ids), steps=steps, back=start)

        return dict(ok=False, error='unknown cmd %r' % name)


def releaser():
    while True:
        time.sleep(0.5)
        if last_move[0] and time.monotonic() - last_move[0] > RELEASE_AFTER:
            with lock:
                try:
                    bus.sync_torque(servos, False)
                except Exception:
                    pass
            last_move[0] = 0.0


def handle(conn, addr):
    f = conn.makefile('rwb')
    for line in f:
        line = line.strip()
        if not line:
            continue
        try:
            out = do(json.loads(line.decode('utf-8')))
        except Exception as err:
            out = dict(ok=False, error=repr(err)[:200])
        f.write((json.dumps(out, ensure_ascii=False) + '\n').encode())
        f.flush()
    conn.close()


def main():
    global bus, EXPECT_IDS, SPAN_LIMIT
    ap = argparse.ArgumentParser(description='小蝎身体服务 (9101)')
    ap.add_argument('--expect', default='1-6',
                    help='身上有几个舵机: "6" 或 "1-6" 表示 ID 1..6; "1,3,5" 列具体 ID; 0 不检查')
    ap.add_argument('--port', type=int, default=PORT)
    ap.add_argument('--span', type=int, default=SPAN_LIMIT, help='活动范围 ±N 格')
    a = ap.parse_args()
    EXPECT_IDS = parse_expect(a.expect)
    SPAN_LIMIT = max(10, int(a.span))

    bus = feetech.Feetech()
    found = discover()
    report(found)
    if found:
        log('位置 %s, 活动范围 ±%d' % (origin, a.span))
        bus.sync_torque(found, False)          # 先松着, 等命令再上力
    else:
        log('总线上没有舵机应答, 收到命令时会重扫')
    threading.Thread(target=releaser, daemon=True).start()
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(('0.0.0.0', a.port))
    s.listen(8)
    log('身体服务监听 %d' % a.port)
    while True:
        conn, addr = s.accept()
        threading.Thread(target=handle, args=(conn, addr), daemon=True).start()


if __name__ == '__main__':
    main()
