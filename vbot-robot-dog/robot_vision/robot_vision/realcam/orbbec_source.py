"""Orbbec Gemini 335 真机采集器。

只做三件事：打开流、取帧、把单位换算成方案约定的米制。
不碰任何算法——算法全部复用 core/。

与 RealSense 的关键差异（照抄 D435 代码会直接算错）：
  * pyrealsense2 的 depth_scale 约 0.001，raw * scale = 米
  * Orbbec SDK v2 的 Y16 单位本身就是毫米，get_depth_scale() 返回 1.0
    所以这里固定乘 0.001，不能用 get_depth_scale() 的返回值
  * 65535 是无效值标记，必须和 0 一起剔除
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

MM_TO_M = 0.001
INVALID_RAW = 65535


@dataclass
class Frame:
    """一帧对齐后的数据，单位统一为米。"""

    depth: np.ndarray  # float32, 米, 无效处为 NaN
    color: Optional[np.ndarray]  # BGR uint8
    intrinsics: Tuple[float, float, float, float]  # fx, fy, cx, cy（对应 depth 分辨率）
    stamp: float
    index: int = 0
    meta: Dict[str, float] = field(default_factory=dict)


@dataclass
class DeviceInfo:
    name: str
    vid: int
    pid: int
    serial: str
    firmware: str
    connection: str


class OrbbecSource:
    """Gemini 335 采集源。

    align=True 时启用硬件 D2C，深度被重采样到彩色分辨率，
    此时 intrinsics 必须取彩色内参，否则反投影会整体偏移。
    """

    def __init__(
        self,
        *,
        depth_size: Tuple[int, int] = (848, 480),
        color_size: Tuple[int, int] = (1280, 720),
        fps: int = 30,
        align: bool = True,
        warmup: int = 20,
    ) -> None:
        import pyorbbecsdk as ob

        self._ob = ob
        self.align = align
        self.warmup = warmup

        ctx = ob.Context()
        devs = ctx.query_devices()
        if len(devs) == 0:
            raise RuntimeError("未检测到 Orbbec 设备")
        self.dev = devs[0]

        di = self.dev.get_device_info()
        self.info = DeviceInfo(
            name=di.get_name(),
            vid=di.get_vid(),
            pid=di.get_pid(),
            serial=di.get_serial_number(),
            firmware=di.get_firmware_version(),
            connection=str(di.get_connection_type()),
        )

        self.pipe = ob.Pipeline(self.dev)
        cfg = ob.Config()

        self.depth_profile = self._pick(ob.OBSensorType.DEPTH_SENSOR, depth_size, fps, "Y16")
        self.color_profile = self._pick(ob.OBSensorType.COLOR_SENSOR, color_size, fps, "MJPG")
        cfg.enable_stream(self.depth_profile)
        cfg.enable_stream(self.color_profile)

        if align:
            cfg.set_align_mode(ob.OBAlignMode.HW_MODE)

        self.pipe.start(cfg)
        self._index = 0
        self._depth_intr = self._read_intr(self.depth_profile)
        self._color_intr = self._read_intr(self.color_profile)

        # 丢掉前几帧，等自动曝光和深度收敛
        for _ in range(max(0, warmup)):
            self.pipe.wait_for_frames(1000)

    # ------------------------------------------------------------------ 内部

    def _pick(self, sensor_type, size, fps, fmt_name):
        pl = self.pipe.get_stream_profile_list(sensor_type)
        want_w, want_h = size
        best = None
        for i in range(len(pl)):
            p = pl[i]
            if not hasattr(p, "get_width"):
                continue
            if p.get_width() == want_w and p.get_height() == want_h and p.get_fps() == fps:
                if fmt_name in str(p.get_format()):
                    return p
                best = best or p
        if best is not None:
            return best
        return pl.get_default_video_stream_profile()

    @staticmethod
    def _read_intr(profile):
        intr = profile.get_intrinsic()
        return (float(intr.fx), float(intr.fy), float(intr.cx), float(intr.cy))

    # ------------------------------------------------------------------ 对外

    @property
    def intrinsics(self) -> Tuple[float, float, float, float]:
        """当前深度图分辨率对应的内参。"""
        return self._color_intr if self.align else self._depth_intr

    def read(self, timeout_ms: int = 1000) -> Optional[Frame]:
        ob = self._ob
        fs = self.pipe.wait_for_frames(timeout_ms)
        if fs is None:
            return None

        df = fs.get_depth_frame()
        if df is None:
            return None

        raw = np.frombuffer(df.get_data(), dtype=np.uint16).reshape(df.get_height(), df.get_width())
        depth = raw.astype(np.float32) * MM_TO_M
        depth[(raw == 0) | (raw == INVALID_RAW)] = np.nan

        color = None
        cf = fs.get_color_frame()
        if cf is not None:
            import cv2

            buf = np.frombuffer(cf.get_data(), dtype=np.uint8)
            fmt = str(cf.get_format())
            if "MJPG" in fmt:
                color = cv2.imdecode(buf, cv2.IMREAD_COLOR)
            elif "YUYV" in fmt:
                color = cv2.cvtColor(
                    buf.reshape(cf.get_height(), cf.get_width(), 2), cv2.COLOR_YUV2BGR_YUYV
                )
            else:
                h, w = cf.get_height(), cf.get_width()
                if buf.size == h * w * 3:
                    color = buf.reshape(h, w, 3).copy()

        self._index += 1
        hole = float(np.count_nonzero(~np.isfinite(depth))) / depth.size
        return Frame(
            depth=depth,
            color=color,
            intrinsics=self.intrinsics,
            stamp=time.time(),
            index=self._index,
            meta={"hole": hole, "raw_scale_reported": float(df.get_depth_scale())},
        )

    def read_many(self, n: int, timeout_ms: int = 1000) -> List[Frame]:
        out: List[Frame] = []
        while len(out) < n:
            f = self.read(timeout_ms)
            if f is not None:
                out.append(f)
        return out

    def close(self) -> None:
        try:
            self.pipe.stop()
        except Exception:
            pass

    def __enter__(self) -> "OrbbecSource":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
