#!/usr/bin/env python3
"""真机数据采集器 —— 跑在机器狗上（vbot 用户）。

**只用官方 SDK**：所有数据都通过 `/opt/vita/aorta/bin/aorta` CLI 获取，
环境变量来自官方的 `/opt/vita/aorta/edu/edu_session.json5`（见 /tmp/dog_env.sh）。
不自己写任何 zenoh/ROS 协议，不绕过 EDU 白名单。

数据源（全部官方接口）：
    双目    aorta service call /get_jpeg_images        → JPEG 字节
    雷达    aorta topic echo /lidar_points             → PointCloud2 字节
    位姿    aorta topic echo /odometry
    运动    aorta topic echo /locomotion/status  /servo/status
    状态机  aorta topic echo /system/sm_status
    电池    aorta topic echo /bms_state
    感知    aorta topic echo /perception/detections2d
动作：
    aorta action send --non-blocking --json @file /rcp/execute_task
    aorta action wait --goal-id ... --goal-secret ...
    aorta service call /display_node/play_emotion
    aorta service call /set_speak

HTTP 接口（给监控面板 / 巡逻大脑用）：
    GET  /                  面板
    GET  /api/state         JSON 快照
    GET  /api/left.jpg      左目
    GET  /api/right.jpg     右目
    POST /api/action        {"goal":{DagSpec}}
    POST /api/stop          停止
    POST /api/wake          站立三步
    POST /api/run_mode      {"mode":0}
    POST /api/emotion       {"name":"happy","duration_ms":2000}
    POST /api/speak         {"text":"..."}
"""
import json
import os
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

AORTA = "/opt/vita/aorta/bin/aorta"
VEL = None          # 常驻 /vel_cmd 发布器，第一次 POST /api/vel 时建
ENV = dict(os.environ)
ENV["PATH"] = "/opt/vita/aorta/bin:" + ENV.get("PATH", "")
# 官方 EDU 会话配置——缺这行 aorta 会被访问控制拒绝
ENV["ZENOH_SESSION_CONFIG_URI"] = "/opt/vita/aorta/edu/edu_session.json5"
ENV["RMW_IMPLEMENTATION"] = "rmw_fastrtps_cpp"
ENV["ROS_DOMAIN_ID"] = "178"
ENV["ROS_LOCALHOST_ONLY"] = "1"

SH = {"lock": threading.Lock(), "pose": {}, "lidar": [], "lidar_meta": {},
      "locomotion": {}, "servo": {}, "sm": {}, "bms": {}, "detections": [],
      "left": None, "right": None, "cam_meta": {}, "errors": {},
      "t": 0.0, "hz": {}}


def sh(cmd, timeout=12):
    """跑 aorta 命令。超时必须杀掉整个进程组：
    aorta 是独立子进程，只杀 shell 会留下僵尸 echo 进程，
    之前泄漏 400+ 个 aorta topic echo 把整机线程打满（load 26 / EAGAIN）。"""
    try:
        p = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, env=ENV,
                             start_new_session=True)
    except Exception:
        return "", -1
    try:
        out, _ = p.communicate(timeout=timeout)
        return out, p.returncode
    except subprocess.TimeoutExpired:
        try:
            import signal
            os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        except Exception:
            pass
        try:
            p.communicate(timeout=3)
        except Exception:
            pass
        return "", -1


# ---------------- 官方 CLI 输出的解析 ----------------
def parse_data_array(text, key="data"):
    """从 aorta 输出里抽出 `key: [ ... ]` 的整数数组 → bytes。"""
    i = text.find(key + ": [")
    if i < 0:
        return b""
    i = text.index("[", i) + 1
    depth = 1
    j = i
    while j < len(text) and depth:
        c = text[j]
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
        j += 1
    return bytes(int(x) for x in re.findall(r"\d+", text[i:j - 1]))


def parse_block(text, name):
    """抽出 `name: { x: 1, y: 2, ... }` 里的数值。"""
    m = re.search(re.escape(name) + r":\s*\{([^}]*)\}", text, re.S)
    if not m:
        return {}
    out = {}
    for k, v in re.findall(r"(\w+):\s*(-?[\d.eE+-]+)", m.group(1)):
        try:
            out[k] = float(v)
        except ValueError:
            pass
    return out


def parse_str(text, key):
    m = re.search(re.escape(key) + r':\s*"?([\w/\.\-]+)"?', text)
    return m.group(1) if m else None


def parse_num(text, key):
    m = re.search(re.escape(key) + r":\s*(-?[\d.eE+-]+)", text)
    try:
        return float(m.group(1)) if m else None
    except ValueError:
        return None


def parse_bool(text, key):
    m = re.search(re.escape(key) + r":\s*(true|false)", text)
    return None if not m else (m.group(1) == "true")


# ---------------- 采集线程 ----------------
def loop_stereo():
    """官方图像服务：一次拿左右两目。"""
    req = ('{"request":[{"channel_id":0,"width":640,"height":480,'
           '"quality":80,"undistort":false},'
           '{"channel_id":1,"width":640,"height":480,'
           '"quality":80,"undistort":false}]}')
    while True:
        out, rc = sh(f"{AORTA} service call /get_jpeg_images '{req}'", 15)
        if rc == 0 and "response" in out:
            try:
                parts = out.split("response:")
                body = parts[1]
                arrs = []
                i = 0
                while True:
                    k = body.find("data: [", i)
                    if k < 0:
                        break
                    b = parse_data_array(body[k:], "data")
                    if b:
                        arrs.append(b)
                    i = k + 10
                    if len(arrs) >= 2:
                        break
                if arrs:
                    with SH["lock"]:
                        SH["left"] = arrs[0]
                        SH["right"] = arrs[1] if len(arrs) > 1 else arrs[0]
                        SH["cam_meta"] = {
                            "frame": parse_str(body, "frame_id"),
                            "publisher": parse_str(out, "publisher_node"),
                        }
                        SH["errors"].pop("stereo", None)
            except Exception as e:
                with SH["lock"]:
                    SH["errors"]["stereo"] = f"{type(e).__name__}: {e}"
        else:
            with SH["lock"]:
                SH["errors"]["stereo"] = f"rc={rc}"
        time.sleep(0.5)


def loop_lidar():
    while True:
        out, rc = sh(f"{AORTA} topic echo /lidar_points --count 1", 12)
        if rc == 0 and "data:" in out:
            try:
                stride = int(parse_str(out, "point_stride") or 26)
                raw = parse_data_array(out, "data")
                n = len(raw) // stride
                if n > 0:
                    a = np.frombuffer(raw[:n * stride], dtype=np.uint8).reshape(n, stride)
                    pts = np.frombuffer(a[:, 0:12].tobytes(), dtype=np.float32).reshape(n, 3)
                    d = np.linalg.norm(pts, axis=1)
                    keep = (d > 0.05) & (d < 12.0)
                    pts, d = pts[keep], d[keep]
                    raw_n = int(len(pts))
                    if len(pts) > 900:
                        idx = np.linspace(0, len(pts) - 1, 900).astype(int)
                        pts, d = pts[idx], d[idx]
                    with SH["lock"]:
                        SH["lidar"] = [[round(float(p[0]), 3), round(float(p[1]), 3),
                                        round(float(p[2]), 3), round(float(x), 3)]
                                       for p, x in zip(pts, d)]
                        SH["lidar_meta"] = {"frame": parse_str(out, "frame_id"),
                                            "raw_points": raw_n, "kept": int(len(pts)),
                                            "stride": stride}
                        SH["errors"].pop("lidar", None)
            except Exception as e:
                with SH["lock"]:
                    SH["errors"]["lidar"] = f"{type(e).__name__}: {e}"
        else:
            with SH["lock"]:
                SH["errors"]["lidar"] = f"rc={rc}"
        time.sleep(0.6)


def loop_odom():
    while True:
        out, rc = sh(f"{AORTA} topic echo /odometry --count 1", 10)
        if rc == 0 and "pose_position" in out:
            p = parse_block(out, "pose_position")
            q = parse_block(out, "pose_orientation")
            yaw = 0.0
            if q:
                yaw = 2.0 * np.arctan2(q.get("z", 0.0), q.get("w", 1.0))
            with SH["lock"]:
                SH["pose"] = {"x": round(p.get("x", 0), 4), "y": round(p.get("y", 0), 4),
                              "z": round(p.get("z", 0), 4), "yaw": round(float(yaw), 4),
                              "frame": parse_str(out, "frame_id"),
                              "child": parse_str(out, "child_frame_id"),
                              "publisher": parse_str(out, "publisher_node")}
                SH["errors"].pop("odom", None)
        time.sleep(0.3)


def loop_status():
    """aorta topic echo 把提示行打到 stderr，JSON 正文在 stdout——直接解析 stdout。"""
    while True:
        out, rc = sh(f"{AORTA} topic echo /locomotion/status --count 1", 8)
        if rc == 0 and "posture" in out:
            with SH["lock"]:
                SH["locomotion"] = {
                    "posture": parse_str(out, "posture"),
                    "motion": parse_str(out, "motion"),
                    "current_action": parse_str(out, "current_action"),
                    "source": parse_str(out, "source"),
                    "heartbeat_seq": parse_num(out, "heartbeat_seq"),
                }
                SH["errors"].pop("locomotion", None)
        else:
            with SH["lock"]:
                SH["errors"]["locomotion"] = f"rc={rc}"
        out, rc = sh(f"{AORTA} topic echo /bms_state --count 1", 8)
        if rc == 0 and "soc_percent" in out:
            with SH["lock"]:
                SH["bms"] = {
                    "soc": parse_num(out, "soc_percent"),
                    "soh": parse_num(out, "soh_percent"),
                    "voltage_mv": parse_num(out, "voltage_mv"),
                    "current_ma": parse_num(out, "current_ma"),
                    "charging": parse_bool(out, "is_charger_connected"),
                    "charge_state": parse_str(out, "charge_state"),
                }
                SH["errors"].pop("bms", None)
        else:
            with SH["lock"]:
                SH["errors"]["bms"] = f"rc={rc}"
        out, rc = sh(f"{AORTA} topic echo /system/sm_status --count 1", 8)
        if rc == 0 and out.strip():
            with SH["lock"]:
                SH["sm"] = {"raw": out.strip()[:1200]}
                SH["errors"].pop("sm", None)
        out, rc = sh(f"{AORTA} topic echo /servo/status --count 1", 8)
        if rc == 0 and out.strip():
            with SH["lock"]:
                SH["servo"] = {"raw": out.strip()[:1200]}
        time.sleep(0.5)


def loop_detections():
    while True:
        out, rc = sh(f"{AORTA} topic echo /perception/detections2d --count 1", 10)
        if rc == 0:
            boxes = []
            for m in re.finditer(r"center_x:\s*(-?[\d.]+)[\s\S]{0,400}?"
                                 r"center_y:\s*(-?[\d.]+)", out):
                boxes.append([float(m.group(1)), float(m.group(2))])
            with SH["lock"]:
                SH["detections"] = boxes[:40]
        time.sleep(0.8)


# ---------------- HTTP ----------------
class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            try:
                with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                       "dog_panel.html"), "rb") as fh:
                    self._send(200, fh.read(), "text/html; charset=utf-8")
            except FileNotFoundError:
                self._send(404, b"dog_panel.html missing", "text/plain")
            return
        if self.path.startswith("/api/state"):
            with SH["lock"]:
                s = json.loads(json.dumps({k: v for k, v in SH.items() if k != "lock"},
                                          default=str))
            s["t"] = round(time.time(), 2)
            self._send(200, json.dumps(s, ensure_ascii=False).encode(),
                       "application/json; charset=utf-8")
            return
        if self.path.startswith("/api/brief"):
            # 瘦身快照：给大脑每步轮询用。剔除 left/right 两坨原始 JPEG
            # （json default=str 会膨胀成 ~200KB，隧道里 2.25s/次）
            with SH["lock"]:
                s = {
                    "pose": SH.get("pose"),
                    "lidar": SH.get("lidar"),
                    "lidar_meta": SH.get("lidar_meta"),
                    "locomotion": SH.get("locomotion"),
                    "bms": SH.get("bms"),
                    "cam_meta": SH.get("cam_meta"),
                    "detections": [],          # 大脑不用，省流量
                    "errors": dict(SH.get("errors") or {}),
                    "hz": dict(SH.get("hz") or {}),
                }
            s["t"] = round(time.time(), 2)
            self._send(200, json.dumps(s, ensure_ascii=False).encode(),
                       "application/json; charset=utf-8")
            return
        if self.path.startswith("/api/mapmeta"):
            try:
                with open("/tmp/grid_map.json", "rb") as fh:
                    self._send(200, fh.read(), "application/json; charset=utf-8")
            except FileNotFoundError:
                self._send(200, b"{}", "application/json; charset=utf-8")
            return
        if self.path.startswith("/api/map"):
            try:
                with open("/tmp/grid_map.png", "rb") as fh:
                    self._send(200, fh.read(), "image/png")
            except FileNotFoundError:
                self._send(204, b"", "image/png")
            return
        for name in ("left", "right"):
            if self.path.startswith(f"/api/{name}.jpg"):
                with SH["lock"]:
                    b = SH.get(name)
                self._send(200 if b else 204, b or b"", "image/jpeg")
                return
        self._send(404, b"not found", "text/plain")

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n).decode() or "{}")
        except Exception as e:
            self._send(400, json.dumps({"error": str(e)}).encode(), "application/json")
            return

        if self.path.startswith("/api/slam_mode"):
            mode = int(body.get("mode", 2))
            out, rc = sh(f"{AORTA} service call /slam/set_slam_mode "
                         f"'{{\"mode\":{mode}}}' -t 10", 25)
            self._send(200, json.dumps({"ok": rc == 0, "mode": mode,
                                        "out": out[-800:]}, ensure_ascii=False).encode(),
                       "application/json; charset=utf-8")
            return
        if self.path.startswith("/api/action"):
            # 官方两段式：send --non-blocking 拿 Goal ID/Secret → wait 终态
            # 受理 ≠ 完成，必须追终态（官方文档明确要求）
            goal = body.get("goal") or {}
            with open("/tmp/_act.json", "w") as fh:
                json.dump(goal, fh, ensure_ascii=False)
            out, rc = sh(f"{AORTA} action send --non-blocking --json @/tmp/_act.json "
                         f"/rcp/execute_task", 20)
            gid = re.search(r"--goal-id\s+([0-9a-fA-F-]+)", out)
            gsec = re.search(r"--goal-secret\s+([0-9a-fA-F]+)", out)
            res = {"ok": rc == 0, "send": out[-400:]}
            if gid and gsec:
                # 快节奏：只等 5 秒窗口；超时即取消，不拖
                wout, _ = sh(f"{AORTA} action wait --goal-id {gid.group(1)} "
                             f"--goal-secret {gsec.group(1)} --timeout 5 "
                             f"/rcp/execute_task", 12)
                res["wait"] = wout[-600:]
                m = re.search(r"Status:\s*(\S+)", wout)
                res["status"] = m.group(1) if m else "PENDING"
                res["ok"] = (res["status"] == "SUCCEEDED")
                m2 = re.search(r"message:\s*\"([^\"]{0,200})\"", wout)
                if m2:
                    res["message"] = m2.group(1)
                if res["status"] == "PENDING":
                    # 5 秒内没到终态：请求取消，交给上层按位移判定
                    cout, _ = sh(f"{AORTA} action cancel --goal-id {gid.group(1)} "
                                 f"--goal-secret {gsec.group(1)} "
                                 f"/rcp/execute_task", 8)
                    res["cancel"] = cout[-300:]
            self._send(200, json.dumps(res, ensure_ascii=False).encode(),
                       "application/json")
            return
        if self.path.startswith("/api/vel"):
            # 连续速度：一个常驻 rclpy 发布器，20Hz 维持租约。
            # 为什么不用 /api/action：那条路每次要起 2~3 个 aorta CLI 子进程
            # （send + wait + cancel），每个 discovery 1~3s，一步就 5~10s。
            # 这里改速度只是改一个元组，毫秒级返回，狗边走边改方向。
            global VEL
            if self.path.startswith("/api/vel/stop"):
                if VEL is not None:
                    try:
                        VEL.halt()
                    except Exception as e:
                        self._send(200, json.dumps({"ok": False, "err": str(e)}).encode(),
                                   "application/json")
                        return
                self._send(200, b'{"ok":true,"stopped":true}', "application/json")
                return
            try:
                if VEL is None:
                    from velocity import VelocityDriver
                    VEL = VelocityDriver()
                vx = float(body.get("vx", 0.0))
                vy = float(body.get("vy", 0.0))
                wz = float(body.get("wz", 0.0))
                if not VEL.start(vx=vx, vy=vy, wz=wz):
                    self._send(200, b'{"ok":false,"err":"velocity init failed"}',
                               "application/json")
                    return
                VEL.update(vx=vx, vy=vy, wz=wz)
                self._send(200, json.dumps({"ok": True, "vx": vx, "vy": vy,
                                            "wz": wz}).encode(), "application/json")
            except Exception as e:
                self._send(200, json.dumps({"ok": False, "err": str(e)}).encode(),
                           "application/json")
            return
        if self.path.startswith("/api/stop"):
            # 官方停止：先停 RCP 任务（DagSpec + 空 nodes），官方要求退出前显式停止
            goal = {"source": "robot_dog", "input_type": "DagSpec",
                    "input": {"task_id": f"stop_{int(time.time()*1000)}",
                              "required_resources": [], "nodes": []}}
            with open("/tmp/_stop.json", "w") as fh:
                json.dump(goal, fh)
            out, rc = sh(f"{AORTA} action send --non-blocking --json @/tmp/_stop.json "
                         f"/rcp/execute_task", 12)
            self._send(200, json.dumps({"ok": rc == 0, "out": out[-300:]}).encode(),
                       "application/json")
            return
        if self.path.startswith("/api/wake"):
            # 官方站立三步（实测有效）：
            #   1) /system/power_saving/enable {}              解除休眠
            #   2) /locomotion/control_enable {"enable":true} 恢复控制回路
            #   3) /locomotion/set_run_mode {"mode":0}        站起来
            steps = []
            for svc, req in (("/system/power_saving/enable", "{}"),
                             ("/locomotion/control_enable", '{"enable":true}'),
                             ("/locomotion/set_run_mode", '{"mode":0}')):
                o, rc = sh(f"{AORTA} service call {svc} '{req}'", 20)
                m = re.search(r"status:\s*(\S+)", o)
                msg = re.search(r'message:\s*"([^"]*)"', o)
                steps.append({"svc": svc, "status": m.group(1) if m else None,
                              "message": msg.group(1) if msg else None})
                time.sleep(1.5)
            self._send(200, json.dumps({"steps": steps}, ensure_ascii=False).encode(),
                       "application/json")
            return
        if self.path.startswith("/api/run_mode"):
            o, rc = sh(f"{AORTA} service call /locomotion/set_run_mode "
                       f'{{"mode":{int(body.get("mode", 0))}}}', 20)
            self._send(200, json.dumps({"ok": rc == 0, "out": o[-400:]}).encode(),
                       "application/json")
            return
        if self.path.startswith("/api/emotion"):
            req = json.dumps({"name": body.get("name", "happy"),
                              "duration_ms": int(body.get("duration_ms", 2000))})
            out, rc = sh(f"{AORTA} service call /display_node/play_emotion '{req}'", 15)
            self._send(200, json.dumps({"ok": rc == 0, "out": out[-300:]}).encode(),
                       "application/json")
            return
        if self.path.startswith("/api/speak"):
            req = json.dumps({"text": body.get("text", "")})
            out, rc = sh(f"{AORTA} service call /set_speak '{req}'", 15)
            self._send(200, json.dumps({"ok": rc == 0, "out": out[-300:]}).encode(),
                       "application/json")
            return
        self._send(404, b"not found", "text/plain")


def main():
    for fn in (loop_stereo, loop_lidar, loop_odom, loop_status, loop_detections):
        threading.Thread(target=fn, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", 8766), H)
    print("[dog_collector] http://0.0.0.0:8766/  数据源=官方 aorta CLI", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
