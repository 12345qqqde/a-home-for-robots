"""电子皮肤输入：位置 + 按压程度，用于区分误触和真实按压。

机械狗自带的 /uwb/head_touch 只有开关量（total_count 计数），
判不了误触也测不出力度。电子皮肤能给出精确位置和按压程度，这是真实交互必需的。

皮肤数据源（按优先级）：
  1. serial  —— 串口读皮肤模块（最常见，UART 输出 JSON 或 CSV）
  2. i2c     —— I2C 读寄存器（压力阵列常见）
  3. sim     —— 模拟，含位置和压力，用于开发调试

上层只用 `SkinReading`，换数据源不改决策代码。
"""
from __future__ import annotations

import json
import math
import random
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

# 身体部位分区。坐标系：x 向右，y 向前，单位米；原点是身体中心。
# 范围是 (xmin, xmax, ymin, ymax)，按你皮肤的实际贴附位置改。
BODY_ZONES: Dict[str, Tuple[float, float, float, float]] = {
    "head":     (-0.08, 0.08, 0.18, 0.32),    # 头
    "jaw":      (-0.06, 0.06, 0.12, 0.18),    # 下巴
    "backhead": (-0.08, 0.08, 0.10, 0.18),    # 后脑勺
    "back":     (-0.09, 0.09, -0.10, 0.10),   # 背
    "side_l":   (-0.14, -0.09, -0.12, 0.12),  # 左侧身
    "side_r":   (0.09, 0.14, -0.12, 0.12),    # 右侧身
    "butt":     (-0.08, 0.08, -0.26, -0.10),  # 屁股
}


@dataclass
class SkinReading:
    """一帧皮肤读数。"""

    x: float                 # 触摸点 x（米）
    y: float                 # 触摸点 y（米）
    pressure: float          # 按压程度，0~1
    stamp: float = field(default_factory=time.time)
    size: float = 0.0        # 接触面积（可选），辅助判断是手指还是手掌
    raw: Optional[Dict] = None

    def zone(self) -> str:
        """触摸点落在哪个身体部位。"""
        for name, (x0, x1, y0, y1) in BODY_ZONES.items():
            if x0 <= self.x <= x1 and y0 <= self.y <= y1:
                return name
        return "unknown"

    def to_dict(self) -> Dict:
        return {
            "x": round(self.x, 4),
            "y": round(self.y, 4),
            "pressure": round(self.pressure, 3),
            "size": round(self.size, 3),
            "zone": self.zone(),
            "stamp": round(self.stamp, 3),
        }


# ---------------------------------------------------------------- 误触过滤


@dataclass
class FilterConfig:
    """区分误触和真实按压的阈值。"""

    # 压力低于这个值直接丢弃（传感器噪声、轻微擦碰）
    min_pressure: float = 0.12
    # 接触面积小于这个值可能是毛刺
    min_size: float = 0.0
    # 有效触摸需要持续多少秒（防抖）
    debounce: float = 0.06
    # 判定为「真实按压」的力度
    press_threshold: float = 0.35
    # 判定为「用力按」的力度
    hard_press_threshold: float = 0.70
    # 触摸点跳变超过这个距离（米）视为滑动，不是原地按压
    max_jitter: float = 0.03
    # 单点持续多久算长按
    long_press_time: float = 0.8
    # 连触判定窗口
    double_window: float = 0.35
    # 滑动超过这个距离算「抚摸」而不是「按压」
    stroke_distance: float = 0.05
    # 持续抚摸时多久重报一次（秒）
    stroke_repeat: float = 0.8


class SkinFilter:
    """把原始读数变成语义化的触摸事件。

    过滤链路：
      压力门限 → 面积门限 → 时间防抖 → 空间抖动 → 分类

    关键：每类语义事件在一次触摸中**只报一次**。
    压力持续超阈值时如果每帧都报，一次按压会触发几十条事件，
    表情会被反复切换，动作会被反复触发。
    """

    def __init__(self, config: Optional[FilterConfig] = None) -> None:
        self.config = config or FilterConfig()
        self._first_seen: Optional[float] = None
        self._last: Optional[SkinReading] = None
        self._press_start: Optional[float] = None
        self._travel = 0.0
        self._last_release = 0.0
        # 一次触摸内已经报过哪些类型 -> 上次报的时间戳，避免重复
        self._reported: Dict[str, float] = {}
        self.touching = False

    def feed(self, r: SkinReading) -> Optional[Dict]:
        """喂一帧读数，返回语义化事件（没有就返回 None）。

        返回的 dict 包含：
          type: touch_start | touch_end | press | hard_press | long_press | stroke | double
          zone, pressure, x, y, duration
        """
        cfg = self.config

        # ---- 压力/面积门限：过滤传感器噪声 ----
        if r.pressure < cfg.min_pressure or r.size < cfg.min_size:
            return self._maybe_end(r)

        # ---- 时间防抖：首次有效读数先不报 ----
        if self._first_seen is None:
            self._first_seen = r.stamp
        if r.stamp - self._first_seen < cfg.debounce and not self.touching:
            return None

        zone = r.zone()

        # ---- 新触摸开始 ----
        if not self.touching:
            self.touching = True
            self._press_start = r.stamp
            self._travel = 0.0
            self._reported = {}
            self._last = r
            is_double = (r.stamp - self._last_release) <= cfg.double_window
            evt_type = "double" if is_double else "touch_start"
            return {
                "type": evt_type,
                "zone": zone,
                "pressure": r.pressure,
                "x": r.x, "y": r.y,
                "duration": 0.0,
            }

        # ---- 触摸持续中 ----
        if self._last is not None:
            self._travel += math.hypot(r.x - self._last.x, r.y - self._last.y)
        self._last = r

        dur = r.stamp - (self._press_start or r.stamp)

        def emit(kind: str) -> Optional[Dict]:
            """每类事件在一次触摸中只报一次。"""
            if kind in self._reported:
                return None
            self._reported[kind] = r.stamp
            return {
                "type": kind,
                "zone": zone,
                "pressure": r.pressure,
                "x": r.x, "y": r.y,
                "duration": dur,
            }

        # 长按：原地按住超过阈值
        if dur >= cfg.long_press_time and self._travel <= cfg.max_jitter:
            return emit("long_press")

        # 抚摸：位移超过阈值。
        # 持续抚摸时按固定间隔重报（而不是每帧），避免表情被反复切换。
        if self._travel >= cfg.stroke_distance:
            now = r.stamp
            last_stroke = self._reported.get("stroke", 0.0)
            self._travel = 0.0
            if now - last_stroke >= cfg.stroke_repeat:
                self._reported["stroke"] = now
                return {
                    "type": "stroke",
                    "zone": zone,
                    "pressure": r.pressure,
                    "x": r.x, "y": r.y,
                    "duration": dur,
                }
            return None

        # 用力按
        if r.pressure >= cfg.hard_press_threshold:
            return emit("hard_press")

        # 普通按压
        if r.pressure >= cfg.press_threshold:
            return emit("press")

        return None

    def _maybe_end(self, r: SkinReading) -> Optional[Dict]:
        """压力降到门限以下 = 触摸结束。"""
        if self.touching:
            self.touching = False
            dur = r.stamp - (self._press_start or r.stamp)
            zone = self._last.zone() if self._last else "unknown"
            self._last_release = r.stamp
            self._first_seen = None
            self._press_start = None
            self._travel = 0.0
            self._reported = {}
            return {
                "type": "touch_end",
                "zone": zone,
                "pressure": r.pressure,
                "x": r.x, "y": r.y,
                "duration": dur,
            }
        self._first_seen = None
        return None


# ---------------------------------------------------------------- 数据源


class SkinSource:
    """皮肤数据源基类。"""

    def read(self) -> Optional[SkinReading]:
        raise NotImplementedError

    def close(self) -> None:
        pass


class SimulatedSkin(SkinSource):
    """模拟皮肤：产生带位置和压力的读数，含噪声和误触。

    用于开发调试，行为尽量贴近真实传感器：
      * 有背景噪声（低压力随机抖动）
      * 有误触（短暂轻微擦碰）
      * 有真实按压（位置稳定、压力上升）
      * 有抚摸（位置移动）
    """

    def __init__(self, script: Optional[List[Dict]] = None, noise: float = 0.03,
                 seed: Optional[int] = None, rate: float = 30.0) -> None:
        self.noise = noise
        self.rate = rate
        self._rng = random.Random(seed)
        self._t0 = time.time()
        self._script = script or self._default_script()
        self._idx = 0
        self._running = True

    @staticmethod
    def _default_script() -> List[Dict]:
        """默认演示脚本：t=开始时刻, dur=持续, zone=部位, kind=类型。"""
        return [
            {"t": 1.0, "dur": 0.25, "zone": "head", "kind": "press"},      # 摸头
            {"t": 3.0, "dur": 0.12, "zone": "back", "kind": "noise"},      # 误触
            {"t": 4.0, "dur": 1.50, "zone": "back", "kind": "long"},       # 长按背
            {"t": 7.0, "dur": 0.20, "zone": "jaw", "kind": "press"},       # 摸下巴
            {"t": 8.0, "dur": 0.15, "zone": "jaw", "kind": "press"},       # 连触
            {"t": 10.0, "dur": 1.20, "zone": "back", "kind": "stroke"},    # 抚摸背
            {"t": 12.5, "dur": 0.40, "zone": "butt", "kind": "hard"},      # 用力拍屁股
            {"t": 15.0, "dur": 0.20, "zone": "head", "kind": "press"},
        ]

    def _zone_center(self, zone: str) -> Tuple[float, float]:
        x0, x1, y0, y1 = BODY_ZONES.get(zone, (-0.05, 0.05, 0.0, 0.1))
        return (x0 + x1) / 2.0, (y0 + y1) / 2.0

    def read(self) -> Optional[SkinReading]:
        if not self._running:
            return None
        now = time.time() - self._t0
        time.sleep(1.0 / self.rate)

        # 找当前生效的脚本项
        active = None
        for item in self._script:
            if item["t"] <= now < item["t"] + item["dur"]:
                active = item
                break
        if active is None:
            # 循环播放
            if now > self._script[-1]["t"] + self._script[-1]["dur"] + 2.0:
                self._t0 = time.time()
            return SkinReading(
                x=self._rng.uniform(-0.02, 0.02),
                y=self._rng.uniform(-0.02, 0.02),
                pressure=max(0.0, self._rng.gauss(0.02, self.noise * 0.5)),
                size=0.0,
            )

        cx, cy = self._zone_center(active["zone"])
        k = (now - active["t"]) / max(active["dur"], 1e-6)
        kind = active["kind"]

        if kind == "noise":
            # 误触：压力低、位置乱跳、短暂
            return SkinReading(
                x=cx + self._rng.uniform(-0.05, 0.05),
                y=cy + self._rng.uniform(-0.05, 0.05),
                pressure=self._rng.uniform(0.05, 0.11),
                size=0.1,
            )

        if kind == "stroke":
            # 抚摸：位置沿 y 方向移动
            y0, y1 = BODY_ZONES[active["zone"]][2], BODY_ZONES[active["zone"]][3]
            return SkinReading(
                x=cx + self._rng.gauss(0, 0.005),
                y=y0 + (y1 - y0) * k,
                pressure=0.45 + self._rng.gauss(0, 0.03),
                size=0.6,
            )

        # press / long / hard：位置稳定，压力按类型
        target = {"press": 0.5, "long": 0.55, "hard": 0.85}[kind]
        # 压力先升后降，模拟真实按压曲线
        curve = math.sin(k * math.pi) if kind != "long" else min(1.0, k * 4)
        p = target * (0.6 + 0.4 * curve) + self._rng.gauss(0, 0.02)
        return SkinReading(
            x=cx + self._rng.gauss(0, 0.004),
            y=cy + self._rng.gauss(0, 0.004),
            pressure=max(0.0, p),
            size=0.4 if kind != "hard" else 0.7,
        )

    def close(self) -> None:
        self._running = False


class SerialSkin(SkinSource):
    """串口皮肤模块。

    支持两种常见格式：
      JSON  每行一个：{"x":0.02,"y":0.15,"p":0.6,"s":0.4}
      CSV   每行：x,y,pressure,size

    用法：
        SerialSkin("/dev/ttyS1", baud=115200, fmt="json")
    """

    def __init__(self, port: str, baud: int = 115200, fmt: str = "json") -> None:
        import serial  # pyserial

        self.ser = serial.Serial(port, baud, timeout=0.2)
        self.fmt = fmt

    def read(self) -> Optional[SkinReading]:
        line = self.ser.readline()
        if not line:
            return None
        try:
            if self.fmt == "json":
                d = json.loads(line.decode("utf-8", errors="replace").strip())
                return SkinReading(
                    x=float(d.get("x", 0.0)), y=float(d.get("y", 0.0)),
                    pressure=float(d.get("p", d.get("pressure", 0.0))),
                    size=float(d.get("s", d.get("size", 0.0))),
                )
            parts = line.decode("utf-8", errors="replace").strip().split(",")
            return SkinReading(
                x=float(parts[0]), y=float(parts[1]),
                pressure=float(parts[2]) if len(parts) > 2 else 0.0,
                size=float(parts[3]) if len(parts) > 3 else 0.0,
            )
        except (ValueError, IndexError, json.JSONDecodeError):
            return None  # 解析失败的行直接跳过

    def close(self) -> None:
        try:
            self.ser.close()
        except Exception:
            pass


class I2cSkin(SkinSource):
    """I2C 压力阵列。

    寄存器布局（按你的模块改）：
      0x00  触摸点数 (uint8)
      0x01  x 高字节, 0x02 x 低字节 (int16, 0.1mm)
      0x03  y 高字节, 0x04 y 低字节
      0x05  压力 (uint8, 0~255)
      0x06  面积 (uint8)
    """

    def __init__(self, bus: int = 1, addr: int = 0x2A) -> None:
        import smbus2  # type: ignore

        self.bus = smbus2.SMBus(bus)
        self.addr = addr

    def read(self) -> Optional[SkinReading]:
        try:
            n = self.bus.read_byte_data(self.addr, 0x00)
            if n == 0:
                return SkinReading(x=0.0, y=0.0, pressure=0.0, size=0.0)
            blk = self.bus.read_i2c_block_data(self.addr, 0x01, 6)
            x = int.from_bytes(bytes(blk[0:2]), "big", signed=True) / 10000.0
            y = int.from_bytes(bytes(blk[2:4]), "big", signed=True) / 10000.0
            return SkinReading(x=x, y=y, pressure=blk[4] / 255.0, size=blk[5] / 255.0)
        except Exception:
            return None

    def close(self) -> None:
        try:
            self.bus.close()
        except Exception:
            pass


def make_source(kind: str, **kw) -> SkinSource:
    """工厂：按名字建数据源。"""
    if kind == "sim":
        return SimulatedSkin(**kw)
    if kind == "serial":
        return SerialSkin(**kw)
    if kind == "i2c":
        return I2cSkin(**kw)
    raise ValueError(f"未知数据源 {kind!r}，可选 sim/serial/i2c")
