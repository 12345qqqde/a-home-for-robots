# -*- coding: utf-8 -*-
"""skin_source.py — 电子皮肤数据源适配层（接口占位，需要你自己实现）

## 为什么这里是空的

本项目的电子皮肤由第三方厂家供货。它的 USB 通信协议——设备标识、端点地址、
帧同步头、包长、校验方式、字段布局、采样率——属于厂家的商业机密，**不随本仓库发布**。
不同厂家的皮肤协议完全不同，所以这一层必须由使用方自己对接。

## 你需要实现的三样东西

主程序 `x5_p3_live_eyes.py` 只依赖下面三个名字，把它们的实现补上即可：

1. `open_skin()` → 返回一个带 `.read()` 的对象；没插设备时返回 `None`。
   `.read()` 应返回**一段原始字节**（一次 USB 读取的内容），超时返回 `None` 或 `b''`。

2. `FastDecoder` → 把字节流切成"帧"。
   - `.feed(raw: bytes)` → `(frames, extras)`：`frames` 是帧的可迭代对象，
     每个元素会被原样传给 `LiveEngine.push_frame()`；`extras` 可忽略。
   - `.stats` → 至少包含 `pkt_c`（累计包数）和 `bad_crc`（校验失败数），用于日志与面板。

3. `LiveEngine` → 收帧、建立基线、切事件、判手势。
   - `LiveEngine(model, use_cap, port=..., quiet=...)`
   - `.push_frame(frame, now)` → 判定出一个完整动作时返回
     `{'label': 0|1|2, 'dur': 秒, 'lat': 毫秒}`，否则返回 `None`。
     0=抚摸 1=拍打 2=按压（与 `x5_face.GESTURES` 对应）。
   - 供显示层读取的属性：`.ready`、`.in_event`、`.n_frame`、`.thr`、`.base`、`.ehist`。

## 最小实现示例

假设你的皮肤每次读取就是一个完整的 32×32 uint16 压力帧：

```python
import numpy as np, usb.core, usb.util
from collections import deque
from gesture_features import make_window, hand_feat, energy   # 本仓库已有的特征算法

EP_IN, FRAME_BYTES = 0x81, 32 * 32 * 2      # 换成你的端点与帧长

class _Skin:
    def __init__(self, dev):
        self.dev = dev
    def read(self, timeout_ms=1000):
        try:
            return bytes(self.dev.read(EP_IN, FRAME_BYTES, timeout=timeout_ms))
        except usb.core.USBTimeoutError:
            return None

def open_skin():
    dev = usb.core.find(idVendor=0xXXXX, idProduct=0xXXXX)   # 换成你的 VID:PID
    if dev is None:
        return None
    usb.util.claim_interface(dev, 0)
    return _Skin(dev)

class FastDecoder:
    def __init__(self):
        self.stats = {'pkt_c': 0, 'bad_crc': 0}
    def feed(self, raw):
        frame = np.frombuffer(raw, '<u2').reshape(32, 32).astype(np.float32)
        self.stats['pkt_c'] += 1
        return [frame], None
```

`LiveEngine` 可以直接复用本仓库的模型与特征：

```python
from p3_board_numpy import predict

class LiveEngine:
    ...
    def push_frame(self, frame, now):
        self.n_frame += 1
        self.base = ...            # 你决定怎么建基线（例如取前 N 帧的中位数）
        self.thr = ...
        # 事件切分 + 特征 + predict(...) → 返回 dict 或 None
```

## 没有实现时会发生什么

下面给的是一个"空实现"：程序能正常启动，表情、TTS、舵机都不受影响，
只是永远收不到触摸事件（日志里 `skin 0 fps`）。这样你可以先跑通显示与语音，
再回头接皮肤。
"""
import time
from collections import deque

import numpy as np

# 皮肤的物理规格（不是协议）：32×32 压力阵列 + 5 通道电容
RES = 32
CAP_CH = 5


class _NullSkin:
    """没接皮肤时的占位：永远读不到数据，但不会让主循环空转烧 CPU。"""

    def read(self, timeout_ms=1000):
        time.sleep(0.05)
        return None


def open_skin():
    """返回皮肤数据源。实现自己的协议时替换这个函数。"""
    return _NullSkin()


class FastDecoder:
    """把 USB 字节流切成帧。协议解析请在这里实现。"""

    def __init__(self):
        self.stats = {'pkt_c': 0, 'bad_crc': 0}
        self._warned = False

    def feed(self, raw):
        if not self._warned:
            print('[skin_source] 未实现协议解析：请按你的皮肤协议改写 FastDecoder.feed()',
                  flush=True)
            self._warned = True
        return [], None


class LiveEngine:
    """基线、事件切分与判定。默认什么都不做，只维持显示层需要的属性。"""

    def __init__(self, model=None, use_cap=False, port=None, quiet=False):
        self.model = model
        self.use_cap = use_cap
        self.ready = False          # 基线是否已建立
        self.in_event = False       # 当前是否处于一次接触中
        self.n_frame = 0            # 累计帧数
        self.thr = 0.0              # 触发阈值（压力单位）
        self.base = np.zeros((RES, RES), np.float32)   # 基线压力图
        self.ehist = deque(maxlen=600)                 # 能量历史，面板画曲线用
        self._warned = False

    def push_frame(self, frame, now=None):
        self.n_frame += 1
        if not self._warned:
            print('[skin_source] 未实现判定逻辑：请改写 LiveEngine.push_frame()', flush=True)
            self._warned = True
        return None
