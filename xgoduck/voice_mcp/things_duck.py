# -*- coding: utf-8 -*-
"""Duck 物模型：把小鸭 9527 控制 API 映射成 LLM 可调用的工具。

安全逻辑与 duckctl.py / voice_ctl.py 一致：
  twist = [vx, vy, wz]  vx∈[-0.2,0.2] vy∈[-0.3,0.3] wz∈[-1.0,1.0]
  head  = 4 路，每路 ∈[-1.0,1.0]
  mouth ∈ [0, 30] 度
"""

import json
import time
import urllib.error
import urllib.request

from .thing import Thing, Parameter, ValueType

MAX_VX = 0.2
MAX_VY = 0.3
MAX_WZ = 1.0
MAX_HEAD = 1.0
MAX_MOUTH = 30.0
STREAM_HZ = 20.0  # 板端 250ms 收不到指令会自己停，这里 50ms 一条


class DuckError(RuntimeError):
    pass


class DuckClient:
    def __init__(self, host="172.20.10.6", port=9527, timeout=4.0):
        self.base = "http://%s:%d" % (host, port)
        self.timeout = timeout

    def _req(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data,
                                     headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace").strip()
            raise DuckError("HTTP %s %s -> %s" % (e.code, path, detail))
        except (urllib.error.URLError, OSError) as e:
            raise DuckError("连不上 %s（%s）" % (self.base, e))
        return json.loads(raw) if raw else {}

    def get(self, path):
        return self._req("GET", path)

    def post(self, path, body=None):
        return self._req("POST", path, body if body is not None else {})

    def version(self):
        return self.get("/api/version")

    def status(self):
        return self.get("/api/status")

    def set_mode(self, mode):
        return self.post("/api/mode", {"mode": mode})

    def sitstand(self, action):
        return self.post("/api/sitstand", {"action": action})

    def command(self, twist=None, head=None, mouth=None):
        body = {}
        if twist is not None:
            vx, vy, wz = (float(v) for v in twist)
            body["twist"] = [
                max(-MAX_VX, min(MAX_VX, vx)),
                max(-MAX_VY, min(MAX_VY, vy)),
                max(-MAX_WZ, min(MAX_WZ, wz)),
            ]
        if head is not None:
            body["head"] = [max(-MAX_HEAD, min(MAX_HEAD, float(v))) for v in head]
        if mouth is not None:
            body["mouth"] = max(0.0, min(MAX_MOUTH, float(mouth)))
        return self.post("/api/command", body)


class DuckThing(Thing):
    """小鸭设备：在线时注册全部工具，离线时只留状态属性。"""

    def __init__(self, host="172.20.10.6", port=9527):
        super().__init__(
            "Duck",
            "桌面小鸭机器人（Arduino UNO Q）。可以坐下、站起、走路、转圈、张嘴、点头、摇头。",
        )
        self.client = DuckClient(host, port)
        self._online = False
        self._version = None
        try:
            self._version = self.client.version()
            self._online = True
        except DuckError:
            pass

        self.add_property("online", "小鸭是否在线", lambda: self._online)
        self.add_property("mode", "当前控制模式", lambda: self.client.status().get("mode"))

        if not self._online:
            return

        self.add_method("GetStatus",
                        "查询小鸭实时状态（模式、控制就绪、电压、故障）",
                        [], self._get_status)
        self.add_method("Sit", "让小鸭坐下（坐下动作由板端 sitstand 策略模型执行）",
                        [], self._sit)
        self.add_method("Stand", "让小鸭站起",
                        [], self._stand)
        self.add_method("Stop", "立即停止所有运动，速度归零",
                        [], self._stop)
        self.add_method("Move",
                        "让小鸭移动一小段时间，结束后自动停止",
                        [
                            Parameter("direction", "方向: forward/backward/left/right",
                                      ValueType.STRING, True),
                            Parameter("speed", "速度 0-0.2，默认 0.2",
                                      ValueType.NUMBER, False),
                            Parameter("duration", "持续秒数 0.1-3.0，默认 1.0",
                                      ValueType.NUMBER, False),
                        ], self._move)
        self.add_method("Mouth", "控制嘴巴张开角度（0-30 度）",
                        [Parameter("angle", "张开角度 0-30", ValueType.NUMBER, True)],
                        self._mouth)
        self.add_method("Nod", "点头", [], self._nod)
        self.add_method("Shake", "摇头", [], self._shake)
        self.add_method("Spin", "原地转一圈", [], self._spin)

    # ------------------------------------------------------------ handlers

    def _get_status(self, params):
        st = self.client.status()
        keep = {}
        for k in ("mode", "control_ready", "full_robot_ready", "voltage_v",
                  "fault_hold", "last_error", "imu_ok", "input_source"):
            if k in st:
                keep[k] = st[k]
        return {"status": "success", "data": keep}

    def _sit(self, params):
        return {"status": "success", "result": self.client.sitstand("sit")}

    def _stand(self, params):
        return {"status": "success", "result": self.client.sitstand("stand")}

    def _stop(self, params):
        return {"status": "success", "result": self.client.command(twist=[0, 0, 0])}

    def _move(self, params):
        direction = (params[0].get_value() or "").strip().lower()
        speed = params[1].get_value()
        duration = params[2].get_value()

        table = {"forward": (1, 0), "backward": (-1, 0),
                 "left": (0, 1), "right": (0, -1)}
        if direction not in table:
            return {"status": "error",
                    "message": "无效方向: %s，应为 forward/backward/left/right" % direction}
        try:
            speed = 0.2 if speed is None else max(0.0, min(MAX_VX, float(speed)))
            duration = 1.0 if duration is None else max(0.1, min(3.0, float(duration)))
        except (TypeError, ValueError):
            return {"status": "error", "message": "speed/duration 必须是数字"}

        sign_x, sign_y = table[direction]
        vx, vy = sign_x * speed, sign_y * speed
        self.client.set_mode("policy")
        end = time.monotonic() + duration
        sent = 0
        try:
            while time.monotonic() < end:
                self.client.command(twist=[vx, vy, 0.0])
                sent += 1
                time.sleep(1.0 / STREAM_HZ)
        finally:
            try:
                self.client.command(twist=[0, 0, 0])
            except Exception:
                pass
        return {"status": "success", "sent": sent, "duration": duration}

    def _mouth(self, params):
        try:
            angle = float(params[0].get_value())
        except (TypeError, ValueError):
            return {"status": "error", "message": "angle 必须是数字"}
        angle = max(0.0, min(MAX_MOUTH, angle))
        return {"status": "success", "result": self.client.command(mouth=angle)}

    def _nod(self, params):
        self.client.command(head=[0.35, 0, 0, 0])
        time.sleep(0.4)
        self.client.command(head=[-0.25, 0, 0, 0])
        time.sleep(0.4)
        self.client.command(head=[0, 0, 0, 0])
        return {"status": "success"}

    def _shake(self, params):
        self.client.command(head=[0, 0, 0.35, 0])
        time.sleep(0.4)
        self.client.command(head=[0, 0, -0.35, 0])
        time.sleep(0.4)
        self.client.command(head=[0, 0, 0, 0])
        return {"status": "success"}

    def _spin(self, params):
        self.client.set_mode("policy")
        end = time.monotonic() + 2.0
        try:
            while time.monotonic() < end:
                self.client.command(twist=[0, 0, 0.6])
                time.sleep(1.0 / STREAM_HZ)
        finally:
            try:
                self.client.command(twist=[0, 0, 0])
            except Exception:
                pass
        return {"status": "success"}