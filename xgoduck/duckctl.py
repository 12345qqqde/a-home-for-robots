#!/usr/bin/env python3
"""RDK S100 -> XGO-Duck 控制桥

鸭子（Arduino UNO Q）自带 FastAPI 运行时，监听 9527。本脚本只用标准库，
把 /api/* 包成命令行 + 安全检查，供 S100 作为"外挂大脑"下发指令。

安全约束（与板端 controller.py 的校验一致，这里再挡一层）：
  twist = [vx, vy, wz]   walking 时 vx ∈ [-0.2, 0.2]，vy ∈ [-0.3, 0.3]，wz ∈ [-1.0, 1.0]
  head  = [4 路]         每路 ∈ [-1.0, 1.0] 弧度
  mouth ∈ [0, 30] 度

用法：
  python3 duckctl.py --host 192.168.1.227 probe
  python3 duckctl.py --host 192.168.1.227 status
  python3 duckctl.py --host 192.168.1.227 mode policy
  python3 duckctl.py --host 192.168.1.227 walk --vx 0.10 --duration 2.0
  python3 duckctl.py --host 192.168.1.227 walk --vx 0 --wz 0.4 --duration 1.5
  python3 duckctl.py --host 192.168.1.227 head 0.3 0 0 0
  python3 duckctl.py --host 192.168.1.227 mouth 15
  python3 duckctl.py --host 192.168.1.227 pick
  python3 duckctl.py --host 192.168.1.227 roulade
  python3 duckctl.py --host 192.168.1.227 sitstand up
  python3 duckctl.py --host 192.168.1.227 stop
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request

DEFAULT_PORT = 9527
MAX_VX = 0.2
MAX_VY = 0.3
MAX_WZ = 1.0
MAX_HEAD = 1.0
MAX_MOUTH = 30.0
STREAM_HZ = 20.0          # 板端 250 ms 收不到指令会自己停，这里 50 ms 一条
VALID_MODES = ("shadow", "off", "hold", "policy", "calibrate", "servo_debug")


class DuckError(RuntimeError):
    pass


class Duck:
    def __init__(self, host, port=DEFAULT_PORT, timeout=3.0):
        self.base = "http://%s:%d" % (host, port)
        self.timeout = timeout

    def _req(self, method, path, body=None):
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data,
                                     headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")
            raise DuckError("HTTP %s %s -> %s" % (e.code, path, detail.strip()))
        except (urllib.error.URLError, OSError) as e:
            raise DuckError("连不上 %s（%s）" % (self.base, e))
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"raw": raw}

    def get(self, path):
        return self._req("GET", path)

    def post(self, path, body=None):
        return self._req("POST", path, body if body is not None else {})

    def status(self):
        return self.get("/api/status")

    def set_mode(self, mode):
        if mode not in VALID_MODES:
            raise DuckError("未知模式 %r，可选：%s" % (mode, ", ".join(VALID_MODES)))
        return self.post("/api/mode", {"mode": mode})

    def command(self, twist=None, head=None, mouth=None):
        body = {}
        if twist is not None:
            vx, vy, wz = (float(v) for v in twist)
            if abs(vx) > MAX_VX or abs(vy) > MAX_VY or abs(wz) > MAX_WZ:
                raise DuckError("twist 超限：vx<=%.2f vy<=%.2f wz<=%.2f" % (MAX_VX, MAX_VY, MAX_WZ))
            body["twist"] = [vx, vy, wz]
        if head is not None:
            vals = [float(v) for v in head]
            if len(vals) != 4 or any(abs(v) > MAX_HEAD for v in vals):
                raise DuckError("head 需要 4 个值，每个在 [-1, 1]")
            body["head"] = vals
        if mouth is not None:
            m = float(mouth)
            if not 0 <= m <= MAX_MOUTH:
                raise DuckError("mouth 需在 0..%.0f 度" % MAX_MOUTH)
            body["mouth"] = m
        return self.post("/api/command", body)

    def stop(self):
        return self.command(twist=[0.0, 0.0, 0.0])

    def pick(self):
        return self.post("/api/pick", {})

    def roulade(self):
        return self.post("/api/roulade", {})

    def sitstand(self, action):
        return self.post("/api/sitstand", {"action": action})

    def kick(self, side):
        return self.post("/api/right_kick" if side == "right" else "/api/left_kick", {})

    def walk(self, vx=0.0, vy=0.0, wz=0.0, duration=1.0, hz=STREAM_HZ):
        vx = max(-MAX_VX, min(MAX_VX, float(vx)))
        vy = max(-MAX_VY, min(MAX_VY, float(vy)))
        wz = max(-MAX_WZ, min(MAX_WZ, float(wz)))
        period = 1.0 / hz
        sent = 0
        end = time.monotonic() + float(duration)
        try:
            while time.monotonic() < end:
                self.command(twist=[vx, vy, wz])
                sent += 1
                time.sleep(period)
        finally:
            try:
                self.stop()
            except DuckError as e:
                print("!! 归零失败：%s" % e, file=sys.stderr)
        return {"ok": True, "sent": sent, "twist": [vx, vy, wz], "seconds": duration}


def summarize(st):
    keys = ("mode", "roller_mode", "heading_hold", "missing_joint_ids",
            "servo_online", "control_hz", "feedback_hz", "battery_v", "version")
    out = {k: st[k] for k in keys if k in st}
    return out or st


def build_parser():
    p = argparse.ArgumentParser(description="RDK S100 -> XGO-Duck 控制桥")
    p.add_argument("--host", required=True, help="鸭子（UNO Q）的 IP")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--timeout", type=float, default=3.0)
    p.add_argument("--json", action="store_true", help="输出原始 JSON")

    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("probe", help="只测连通性")
    sub.add_parser("status", help="读 /api/status")
    sp = sub.add_parser("mode", help="切模式")
    sp.add_argument("mode", choices=VALID_MODES)
    sp = sub.add_parser("walk", help="持续下发速度并自动归零")
    sp.add_argument("--vx", type=float, default=0.0)
    sp.add_argument("--vy", type=float, default=0.0)
    sp.add_argument("--wz", type=float, default=0.0)
    sp.add_argument("--duration", type=float, default=1.0)
    sp.add_argument("--hz", type=float, default=STREAM_HZ)
    sp = sub.add_parser("head", help="头颈 4 路（弧度）")
    sp.add_argument("values", nargs=4, type=float)
    sp = sub.add_parser("mouth", help="嘴 0-30 度")
    sp.add_argument("value", type=float)
    sub.add_parser("stop", help="twist 归零")
    sub.add_parser("pick", help="叼取动作")
    sub.add_parser("roulade", help="翻滚动作")
    sp = sub.add_parser("sitstand", help="坐下/站起")
    sp.add_argument("action", choices=("sit", "stand"))
    sp = sub.add_parser("kick", help="踢腿")
    sp.add_argument("side", choices=("left", "right"))
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    duck = Duck(args.host, args.port, args.timeout)
    try:
        if args.cmd == "probe":
            st = duck.status()
            print("OK %s -> 模式=%s" % (duck.base, st.get("mode", "?")))
            return 0
        if args.cmd == "status":
            st = duck.status()
            print(json.dumps(st if args.json else summarize(st), ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "mode":
            res = duck.set_mode(args.mode)
        elif args.cmd == "walk":
            res = duck.walk(args.vx, args.vy, args.wz, args.duration, args.hz)
        elif args.cmd == "head":
            res = duck.command(head=args.values)
        elif args.cmd == "mouth":
            res = duck.command(mouth=args.value)
        elif args.cmd == "stop":
            res = duck.stop()
        elif args.cmd == "pick":
            res = duck.pick()
        elif args.cmd == "roulade":
            res = duck.roulade()
        elif args.cmd == "sitstand":
            res = duck.sitstand(args.action)
        elif args.cmd == "kick":
            res = duck.kick(args.side)
        else:
            raise DuckError("unknown command")
        print(json.dumps(res, ensure_ascii=False))
        return 0
    except DuckError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
