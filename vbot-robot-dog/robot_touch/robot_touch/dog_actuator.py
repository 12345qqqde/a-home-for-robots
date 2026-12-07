"""机械狗执行器：把决策变成真实的 Aorta 服务调用。

三个执行器：
  * DogEmotion  —— /display_node/play_emotion（139 种表情）
  * DogMotion   —— /locomotion/velocity_command + lowlevel_action
  * DogEarLight —— /light_node/control

环境必须先加载（否则 aorta 找不到）：
    source /tmp/dog_env.sh
"""
from __future__ import annotations

import json
import shlex
import subprocess
import time
from dataclasses import dataclass
from typing import Dict, List, Optional

# ---------------------------------------------------------------- 表情映射

# mode 就是表情名的数字前缀。触摸部位 -> 表情。
ZONE_EMOTION: Dict[str, str] = {
    "head":     "126_PATTING_BACKHEAD",   # 摸后脑勺
    "backhead": "126_PATTING_BACKHEAD",
    "jaw":      "124_CARESS_JAW",         # 摸下巴
    "back":     "134_PATTING_BACK",       # 摸背
    "side_l":   "131_CARESS_SAID",        # 摸侧身
    "side_r":   "131_CARESS_SAID",
    "butt":     "137_PATTING_BUTT",       # 拍屁股
}

# 触摸方式 -> 表情（覆盖部位默认）
KIND_EMOTION: Dict[str, str] = {
    "press":      "019_happy",
    "long_press": "118_ENJOY",
    "hard_press": "117_DIZZY",
    "stroke":     "074_LOVE",
    "double":     "013_surprise_20s",
}

# 备用表情（映射失败时用）
FALLBACK_EMOTION = "019_happy"


def emotion_mode(name: str) -> int:
    """表情名 -> mode 整数（取数字前缀）。"""
    head = name.split("_", 1)[0]
    try:
        return int(head)
    except ValueError:
        return 19  # 019_happy


@dataclass
class DogConfig:
    env_script: str = "/tmp/dog_env.sh"
    timeout: float = 8.0
    # 动作播放时长（毫秒）。-1 = 播完整个序列
    emotion_duration_ms: int = -1
    dry_run: bool = False


class _Aorta:
    """封装 aorta CLI 调用。"""

    def __init__(self, config: DogConfig) -> None:
        self.cfg = config

    def call(self, service: str, request: Dict) -> Dict:
        """调一个 Aorta 服务，返回解析后的响应。

        aorta 的回复是 YAML 风格（`key: value` 嵌套），不是严格 JSON，
        所以这里用正则抽关键字段，不依赖 JSON 解析。
        """
        if self.cfg.dry_run:
            return {"status": "DRY_RUN", "request": request}
        cmd = (
            f"source {shlex.quote(self.cfg.env_script)} >/dev/null 2>&1; "
            f"timeout {self.cfg.timeout} aorta service call "
            f"{shlex.quote(service)} {shlex.quote(json.dumps(request))}"
        )
        r = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True,
                           timeout=self.cfg.timeout + 5)
        out = r.stdout
        return {
            "raw": out.strip(),
            "stderr": r.stderr.strip(),
            "code": r.returncode,
            "status": _field(out, "status"),
            "message": _field(out, "message"),
            "error_code": _field(out, "error_code"),
        }

    def pub(self, topic: str, message: Dict) -> bool:
        """发一条 Aorta 话题消息。"""
        if self.cfg.dry_run:
            return True
        cmd = (
            f"source {shlex.quote(self.cfg.env_script)} >/dev/null 2>&1; "
            f"timeout {self.cfg.timeout} aorta topic pub {shlex.quote(topic)} "
            f"{shlex.quote(json.dumps(message))}"
        )
        r = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True,
                           timeout=self.cfg.timeout + 5)
        return r.returncode == 0



def _is_ok(res: Dict) -> bool:
    """判断服务调用是否成功。

    不同服务的成功字段不一样：
      * display_node 用 status: SUCCESS
      * light_node 用 success: true + message: "... successful"
    所以三个都查一遍。
    """
    if res.get("status") == "SUCCESS":
        return True
    if str(res.get("success", "")).lower() == "true":
        return True
    msg = str(res.get("message", "")).lower()
    return "successful" in msg or "playback started" in msg


def _field(text: str, key: str) -> str:
    """从 YAML 风格回复里抽一个字段值。"""
    import re

    m = re.search(rf"^\s*{re.escape(key)}:\s*(.+?)\s*$", text, re.MULTILINE)
    return m.group(1).strip(' "\'') if m else ""


# ---------------------------------------------------------------- 表情


class DogEmotion:
    """机械狗表情控制（屏幕 + 耳灯联动）。"""

    def __init__(self, config: Optional[DogConfig] = None) -> None:
        self.cfg = config or DogConfig()
        self._aorta = _Aorta(self.cfg)
        self.current = ""
        self._supported: Optional[List[str]] = None

    def supported(self) -> List[str]:
        """查支持的 139 种表情。

        回复里 supported_emotions 是 YAML 列表，用正则抽所有带引号的条目。
        """
        if self._supported is None:
            res = self._aorta.call("/display_node/get_supported_emotions", {})
            raw = res.get("raw", "")
            import re

            self._supported = re.findall(r'"([^"]+)"', raw)
        return self._supported

    def play(self, name: str, duration_ms: Optional[int] = None) -> bool:
        """播放一个表情。name 可以是 '124_CARESS_JAW' 或纯数字 124。"""
        if isinstance(name, int):
            mode = name
            label = str(name)
        else:
            mode = emotion_mode(name)
            label = name

        dur = self.cfg.emotion_duration_ms if duration_ms is None else duration_ms
        res = self._aorta.call("/display_node/play_emotion", {
            "target_state": 1,
            "req_id": f"touch-{int(time.time()*1000)}",
            "pre_check": False,
            "mode": mode,
            "duration_ms": dur,
        })
        ok = _is_ok(res)
        if ok:
            self.current = label
        print(f"[emotion] {'OK' if ok else 'FAIL'} {label} (mode={mode}, {dur}ms) "
              f"{res.get('message', res.get('raw', ''))}", flush=True)
        return ok

    def off(self) -> bool:
        """关掉表情，恢复默认。"""
        res = self._aorta.call("/display_node/play_emotion", {
            "target_state": 0, "req_id": "off", "pre_check": False, "mode": 0, "duration_ms": 0,
        })
        return _is_ok(res)

    def play_for_zone(self, zone: str, kind: str = "press") -> bool:
        """按部位和触摸方式选表情。"""
        name = KIND_EMOTION.get(kind) or ZONE_EMOTION.get(zone) or FALLBACK_EMOTION
        # 部位表情优先（更贴合实际被摸的位置）
        if kind in ("press", "long_press", "stroke") and zone in ZONE_EMOTION:
            name = ZONE_EMOTION[zone]
        return self.play(name)


# ---------------------------------------------------------------- 运动


class DogMotion:
    """机械狗运动控制。

    速度控制走 /locomotion/velocity_command，
    姿态动作走 /locomotion/lowlevel_action。
    """

    # 关键帧 -> (vx, vy, wz) 或动作名
    ACTIONS: Dict[str, List[tuple]] = {
        "nod":    [("vel", 0.0, 0.0, 0.0, 0.1)],
        "crouch": [("action", "crouch")],
        "stand":  [("action", "stand")],
        "wave":   [("vel", 0.0, 0.0, 0.6, 0.3), ("vel", 0.0, 0.0, -0.6, 0.3)],
        "wiggle": [("vel", 0.0, 0.1, 0.4, 0.25), ("vel", 0.0, -0.1, -0.4, 0.25)],
        "stop":   [("vel", 0.0, 0.0, 0.0, 0.05)],
    }

    def __init__(self, config: Optional[DogConfig] = None) -> None:
        self.cfg = config or DogConfig()
        self._aorta = _Aorta(self.cfg)
        self.busy = False

    def velocity(self, vx: float = 0.0, vy: float = 0.0, wz: float = 0.0) -> bool:
        """发速度指令（米/秒、弧度/秒）。"""
        msg = {"linear_x": vx, "linear_y": vy, "angular_z": wz}
        ok = self._aorta.pub("/locomotion/velocity_command", msg)
        print(f"[motion] vel vx={vx:+.2f} vy={vy:+.2f} wz={wz:+.2f} {'OK' if ok else 'FAIL'}", flush=True)
        return ok

    def lowlevel_action(self, name: str) -> bool:
        """调底层动作服务。name: crouch / stand 等。"""
        res = self._aorta.call("/locomotion/lowlevel_action", {
            "action": name, "req_id": f"act-{int(time.time()*1000)}",
        })
        ok = _is_ok(res)
        print(f"[motion] action {name} {'OK' if ok else 'FAIL'} {res.get('message', res.get('raw', ''))}", flush=True)
        return ok

    def execute(self, action: str) -> bool:
        """执行一个动作序列。"""
        frames = self.ACTIONS.get(action)
        if not frames:
            print(f"[motion] 未知动作 {action!r}", flush=True)
            return False
        self.busy = True
        try:
            for f in frames:
                if f[0] == "vel":
                    _, vx, vy, wz, hold = f
                    self.velocity(vx, vy, wz)
                    time.sleep(hold)
                else:
                    self.lowlevel_action(f[1])
                    time.sleep(0.4)
        finally:
            self.busy = False
        return True

    def stop(self) -> bool:
        return self.velocity(0.0, 0.0, 0.0)


# ---------------------------------------------------------------- 耳灯


class DogEarLight:
    """耳灯控制。

    字段按 LightControl_Request.msg：mode / red / green / blue / brightness / speed / duration_ms
    基础模式：0=FIXEDCOLOR 1=GRADIENT 2=BREATHING 3=FLASHING 4=CIRCLEANDFLASH 5=PULSE
    """

    MODE_FIXED = 0
    MODE_GRADIENT = 1
    MODE_BREATHING = 2
    MODE_FLASHING = 3
    MODE_PULSE = 5

    def __init__(self, config: Optional[DogConfig] = None) -> None:
        self.cfg = config or DogConfig()
        self._aorta = _Aorta(self.cfg)

    def set(self, r: int, g: int, b: int, duration_ms: int = 2000,
            mode: int = MODE_FIXED, brightness: int = 255, speed: float = 1.0) -> bool:
        res = self._aorta.call("/light_node/control", {
            "target_state": 1,
            "req_id": f"light-{int(time.time()*1000)}",
            "pre_check": False,
            "mode": mode,
            "red": r, "green": g, "blue": b,
            "brightness": brightness,
            "speed": speed,
            "duration_ms": duration_ms,
        })
        ok = _is_ok(res)
        print(f"[light] rgb=({r},{g},{b}) mode={mode} {'OK' if ok else 'FAIL'} "
              f"{res.get('message', '')}", flush=True)
        return ok

    def off(self) -> bool:
        res = self._aorta.call("/light_node/control", {
            "target_state": 0, "req_id": "off", "pre_check": False,
            "mode": 0, "red": 0, "green": 0, "blue": 0, "brightness": 0,
            "speed": 1.0, "duration_ms": 0,
        })
        return _is_ok(res)
