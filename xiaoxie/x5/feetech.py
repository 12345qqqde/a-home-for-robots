#!/usr/bin/env python3
"""飞特 (Feetech) STS3215 串行总线舵机驱动, 只用 Python 标准库 (termios).

在 RDK X5 上通过 UART1 (/dev/ttyS1, 40 针 8=TX 10=RX) 使用. 舵机默认波特率 1000000, 默认 ID 1.

接线 (半双工总线):  X5 TX(8) -- 1 kΩ --+-- 舵机 DATA
                     X5 RX(10) ----------+
                     X5 GND -------------- 舵机 GND   (必须共地)
                     舵机电源 12 V 另接, 不要从 X5 取

寄存器地址为 STS3215 官方表, 并已在实机上用 "写进去 -> 看它动不动" 验证过:
  40 扭矩开关   41 加速度 (0 最快, 最大 254)   42-43 目标位置 (0..4095, 0.088 度/格)
  46-47 目标速度 (0 最快)   48-49 扭矩限制 (1000 = 100%)
  56-57 当前位置   58-59 当前速度   60-61 当前负载   62 电压 (0.1 V)   63 温度 (摄氏度)
  65 状态错误位   66 是否在动   69-70 电流 (6.5 mA)
注意: 这颗舵机 EEPROM 参数区 (约 18..39 号) 比官方表整体靠后 1 个字节, 不要按官方表改那一段.

用法 (在 X5 上):
  python3 feetech.py ping               扫描 ID
  python3 feetech.py dump [ID]          读 0~20 号寄存器 (找 ID 存在哪个地址, 改 ID 前先看这个)
  python3 feetech.py setid 旧 新        改 ID (先只接一个舵机, 改完断电重上电)
  python3 feetech.py info [ID]          读位置 / 速度 / 温度 / 电压
  python3 feetech.py move [ID] 位置     转到位置 (0..4095)
  python3 feetech.py sweep [ID]         从当前位置来回摆三次 (约正负 22 度)
  python3 feetech.py off [ID]           松开扭矩
"""
import os
import select
import sys
import termios
import time

PING, READ, WRITE, SYNCWRITE, RESET = 1, 2, 3, 0x83, 6
TORQUE, ACC, GOAL_POS, GOAL_TIME, GOAL_SPEED, TORQUE_LIMIT = 40, 41, 42, 44, 46, 48
POSITION, SPEED, LOAD, VOLTAGE, TEMP = 56, 58, 60, 62, 63
STATUS, MOVING, CURRENT = 65, 66, 69
DEG = 0.088                               # 每格约 0.088 度


class Feetech:
    def __init__(self, port='/dev/ttyS1', baud=1000000):
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY)
        a = termios.tcgetattr(self.fd)
        a[0] = a[1] = a[3] = 0                      # 原始模式, 无流控, 无回显
        a[2] = termios.CS8 | termios.CLOCAL | termios.CREAD
        rate = getattr(termios, 'B%d' % baud, None)
        if rate is None:
            raise ValueError('baud %d not supported by termios' % baud)
        a[4] = a[5] = rate
        a[6][termios.VMIN] = 0
        a[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, a)
        self.baud = baud
        self._on = set()                       # 已开扭矩的舵机 ID

    def close(self):
        os.close(self.fd)

    def _send(self, sid, cmd, params=b''):
        body = bytes([sid, len(params) + 2, cmd]) + bytes(params)
        termios.tcflush(self.fd, termios.TCIFLUSH)
        os.write(self.fd, b'\xff\xff' + body + bytes([(~sum(body)) & 0xFF]))

    def _recv(self, timeout=0.05):
        """返回 (ID, 错误码, 参数字节) 或 None."""
        buf, end = b'', time.monotonic() + timeout
        while time.monotonic() < end:
            r, _, _ = select.select([self.fd], [], [], 0.002)
            if r:
                buf += os.read(self.fd, 256)
            while buf[:1] != b'\xff' and buf:       # 丢掉帧头之前的字节 (例如自己发出去的回波)
                buf = buf[1:]
            if len(buf) >= 6 and len(buf) >= 4 + buf[3]:
                data = buf[:4 + buf[3]]             # FF FF ID LEN ERR ... CHK
                if (~sum(data[2:-1])) & 0xFF == data[-1]:
                    return data[2], data[4], data[5:-1]
                buf = buf[4 + buf[3]:]
        return None

    def ping(self, sid):
        self._send(sid, PING)
        return self._recv()

    def read(self, sid, addr, n, timeout=0.05):
        self._send(sid, READ, bytes([addr, n]))
        r = self._recv(timeout)
        if r is None or len(r[2]) != n:
            return None
        return r[2]

    def write(self, sid, addr, data):
        self._send(sid, WRITE, bytes([addr]) + bytes(data))
        return self._recv()

    def enable(self, sid, on=True):
        self._on.discard(sid) if not on else None
        r = self.write(sid, TORQUE, [1 if on else 0])
        if on and r and r[1] == 0:
            self._on.add(sid)
        return r

    def torque_off(self, sid):
        return self.enable(sid, False)

    def position(self, sid):
        d = self.read(sid, POSITION, 2)
        return (d[0] | (d[1] << 8)) if d else None

    def move(self, sid, pos, speed=0, acc=0, wait=0.0):
        """走到目标位置并返回当前实际位置.
        顺序必须是 扭矩开 -> 速度 -> 目标: 实测若先发目标再开扭矩, 舵机回执正常但不会动.
        pos 0..4095, speed 0 表示尽快 (常用 300..2000), acc 0 表示最快."""
        pos = int(max(0, min(4095, pos)))
        if sid not in self._on:
            self.enable(sid, True)
        self.write(sid, ACC, [max(0, min(254, int(acc)))])
        self.write(sid, GOAL_SPEED, [speed & 0xFF, (speed >> 8) & 0xFF])
        self.write(sid, GOAL_POS, [pos & 0xFF, (pos >> 8) & 0xFF])
        if wait:
            time.sleep(wait)
        return self.position(sid)

    def sync_move(self, goals, speed=600):
        """一次广播把多个舵机同时送到各自目标 (SYNC WRITE).
        串联的关节必须这样一起动, 一个个发会看到"先动一个再动下一个".
        goals: {sid: pos}"""
        ids = [i for i in goals if i in self._on]
        if not ids:
            return 0
        sp = [speed & 0xFF, (speed >> 8) & 0xFF]
        for sid in ids:
            self.write(sid, GOAL_SPEED, sp)
        params = bytes([GOAL_POS, 2])
        for sid in ids:
            pos = int(max(0, min(4095, goals[sid])))
            params += bytes([sid, pos & 0xFF, (pos >> 8) & 0xFF])
        body = bytes([0xFE, len(params) + 2, SYNCWRITE]) + params
        termios.tcflush(self.fd, termios.TCIFLUSH)
        os.write(self.fd, b'\xff\xff' + body + bytes([(~sum(body)) & 0xFF]))
        return len(ids)

    def sync_torque(self, ids, on=True):
        """对所有舵机开/关扭矩. 返回成功的个数."""
        n = 0
        for sid in ids:
            if self.enable(sid, on):
                n += 1
        return n

    def wait_done(self, sid, goal, timeout=3.0, tol=30):
        """等舵机走到目标附近, 返回最终位置."""
        end, same = time.monotonic() + timeout, 0
        p = self.position(sid)
        while time.monotonic() < end:
            time.sleep(0.15)
            p = self.position(sid)
            if p is None:
                break
            if abs(p - goal) <= tol:
                same += 1
                if same >= 2:
                    break
            else:
                same = 0
        return self.position(sid)

    def sweep(self, sid, span=250, speed=600, times=3):
        """从当前位置出发来回摆动, 结束回到起点, 并松开扭矩."""
        start = self.position(sid)
        goals = []
        for _ in range(times):
            goals += [start + span, start - span]
        goals.append(start)
        out = []
        for g in goals:
            self.move(sid, max(0, min(4095, g)), speed=speed)
            out.append(self.wait_done(sid, g))
        self.torque_off(sid)
        return start, out

    def info(self, sid):
        """位置 / 速度 / 负载 / 电压 / 温度 / 状态. 读不到返回 None."""
        d = self.read(sid, POSITION, 5)
        v = self.read(sid, VOLTAGE, 2)
        s = self.read(sid, STATUS, 2)
        if not d or not v or not s:
            return None
        return dict(pos=d[0] | (d[1] << 8), speed=d[2] | (d[3] << 8), load=d[4],
                    volt=v[0] * 0.1, temp=v[1], status=s[0], moving=s[1])

    def dump(self, sid, n=21):
        """把 0~n-1 号寄存器整段读出来. 改 ID 之前先看这个, 确认 ID 在哪一格."""
        d = self.read(sid, 0, n, timeout=0.1)
        return list(d) if d else None

    def set_id(self, old, new, addr=None):
        """把 ID 从 old 改成 new. 返回 (实际用的地址, 回执).

        飞特官方表里 ID 在 5 号, 但这批货的 EEPROM 参数区整体偏了 1 个字节,
        所以不指定 addr 时先读 5 和 6 号, 哪个等于 old 就用哪个; 都不像就报错,
        让你先 dump 看清楚再手动 --addr, 免得瞎写到波特率/限位那些格子上.

        只接一个舵机做这一步: 两个同 ID 的舵机同时挂总线上会一起应答, 改不干净.
        写完要断电重上电才生效.
        """
        if addr is None:
            for a in (5, 6):
                d = self.read(old, a, 1)
                if d and d[0] == old:
                    addr = a
                    break
            if addr is None:
                raise RuntimeError(
                    'ID %d 的 ID 寄存器没认出 (读 5/6 号都不等于它). '
                    '先 `feetech.py dump %d` 看哪一格等于 %d, 再用 --addr 指定'
                    % (old, old, old))
        r = self.write(old, addr, [new])
        return addr, r


def scan(bus, ids=range(0, 21)):
    found = []
    for sid in ids:
        r = bus.ping(sid)
        if r:
            found.append(sid)
            print('ID %d responded' % sid, flush=True)
    return found


if __name__ == '__main__':
    port = os.environ.get('SERVO_PORT', '/dev/ttyS1')
    baud = int(os.environ.get('SERVO_BAUD', '1000000'))
    bus = Feetech(port, baud)
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'info'
    sid = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 1
    if cmd == 'ping':
        print('scanning %s @ %d ...' % (port, baud))
        print('found:', scan(bus))
    elif cmd == 'dump':
        d = bus.dump(sid)
        if not d:
            print('no reply from ID', sid)
        else:
            print('ID %d 的 0~%d 号寄存器:' % (sid, len(d) - 1))
            for i in range(0, len(d), 10):
                row = d[i:i + 10]
                # 0 号那格标出来, 方便对照官方表定位
                print('  [%2d] %s' % (i, ' '.join('%3d' % v for v in row)))
            print('  提示: 官方表 ID 在 5 号, 若 6 号的值 == %d 则这批货偏移 1 字节' % sid)
    elif cmd == 'setid':
        new = int(sys.argv[3]) if len(sys.argv) > 3 else None
        if new is None:
            print('用法: feetech.py setid 旧ID 新ID [--addr N]')
            bus.close()
            sys.exit(2)
        addr = None
        if '--addr' in sys.argv:
            addr = int(sys.argv[sys.argv.index('--addr') + 1])
        try:
            used, r = bus.set_id(sid, new, addr)
        except RuntimeError as err:
            print('失败:', err)
            bus.close()
            sys.exit(1)
        ok = bool(r) and r[1] == 0
        print('写 %d 号寄存器 (ID %d -> %d): %s' % (used, sid, new, '成功' if ok else '回执异常 %r' % (r,)))
        print('现在断电再上电, 然后 `feetech.py ping` 确认新 ID 在.')
    elif cmd == 'info':
        i = bus.info(sid)
        if not i:
            print('no reply from ID', sid)
        else:
            print('ID %d: position %d (%.1f deg), speed %d, load %d, moving %d, status 0x%02X'
                  % (sid, i['pos'], i['pos'] * DEG, i['speed'], i['load'], i['moving'], i['status']))
            print('voltage %.1f V, temperature %d C' % (i['volt'], i['temp']))
    elif cmd == 'move':
        pos = int(sys.argv[3]) if len(sys.argv) > 3 else 2048
        bus.move(sid, pos, speed=800)
        print('at', bus.wait_done(sid, pos))
    elif cmd == 'sweep':
        start, out = bus.sweep(sid)
        print('start', start, 'reached', out)
    elif cmd == 'off':
        bus.torque_off(sid)
        print('torque off')
    bus.close()
