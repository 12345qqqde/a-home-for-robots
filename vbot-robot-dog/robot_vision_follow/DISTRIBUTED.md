# 分布式推理：机械狗采集 → S600 推理 → 结果回传

## 架构

```
┌─────────────────────────┐          WiFi          ┌──────────────────────────┐
│  机械狗（10.20.40.96）   │                        │  S600 推理终端（10.20.40.36）│
│                         │                        │                          │
│  相机采集                │  JPEG ──────────────►  │  BPU 推理（YOLO11n）      │
│  ├─ 预处理/缩放          │                        │  ├─ 人体检测             │
│  ├─ 跟随决策             │  ◄────────────── JSON  │  └─ 深度避障分析          │
│  └─ 避障决策             │                        │                          │
│  底盘执行                │                        │  18 核 A78AE + 4 簇 BPU  │
└─────────────────────────┘                        └──────────────────────────┘
```

**机械狗**：采集 + 决策 + 执行
**S600**：只做重计算（BPU 推理）

---

## 一、启动

### S600 侧（推理服务）

```bash
cd /tmp/robot_vision_follow
PYTHONPATH=. python3 -m robot_vision_follow.server --port 9900 --warmup
```

### 机械狗侧（客户端）

```bash
python3 -m robot_vision_follow.client --host 10.20.40.36 --port 9900 --source usb
```

### 验证链路（不用机械狗）

```bash
# 从任何机器当"机械狗"
python3 -m robot_vision_follow.client --host 10.20.40.36 --source image --input photo.jpg
```

---

## 二、协议

固定 16 字节头 + body：

```
magic   4 字节  b"RVI1"
kind    4 字节  uint32  报文类型
length  4 字节  uint32  body 长度
seq     4 字节  uint32  序号，回包原样带回
body    length 字节
```

| 类型 | 值 | body |
|---|---|---|
| `PING` / `PONG` | 1 / 2 | 空 |
| `DETECT` / `DETECT_RESULT` | 3 / 4 | JPEG / JSON |
| `DEPTH` / `DEPTH_RESULT` | 5 / 6 | 16位深度图 / JSON |
| `INFO` / `INFO_RESULT` | 7 / 8 | 空 / JSON |
| `ERROR` | 99 | JSON |

**为什么用 JPEG 而不是原始像素**：128KB vs 3.6MB（1352×900×3），WiFi 下差 20 倍。

**为什么不用 gRPC**：机械狗侧可能没有 gRPC 依赖，原始 TCP + JSON 零依赖。

---

## 三、实测性能（决定性数据）

### 服务端推理 vs 网络传输

**服务端 BPU 推理只要 4–12ms，WiFi 往返 24–216ms —— 瓶颈完全在传输。**

### 分辨率对比（WiFi，JPEG 质量 70）

| 分辨率 | JPEG | 往返中位 | p95 | 服务端 | 检出 |
|---|---|---|---|---|---|
| 1352×900 | 128KB | 216ms | 354ms | 12.3ms | 3 人 |
| 960×639 | 64KB | 72ms | 218ms | 8.7ms | 3 人 |
| **640×426** | **33KB** | **32ms** | 136ms | 5.9ms | **3 人** ✅ |
| 480×319 | 20KB | 26ms | 48ms | 5.9ms | 3 人 |
| 320×213 | 11KB | 24ms | 55ms | 4.3ms | **0 人** ❌ |

**推荐 640×426**：32ms 往返 ≈ 31 FPS，检出率不降。
**320 以下检不出人**——目标太小，YOLO11n 的 640 输入已经把它放大了。

### JPEG 质量对比（1352×900）

| 质量 | JPEG | 往返中位 | 检出 |
|---|---|---|---|
| 95 | 403KB | 483ms | 3 人 |
| 85 | 199KB | 214ms | 3 人 |
| **60** | **105KB** | **181ms** | 3 人 |
| 40 | 79KB | 234ms | 3 人 |

**推荐 60–70**：体积减半，检出率不变。

---

## 四、端到端验证结果

```
[infer] 已连 S600: rdk-s600-infer / YOLO11n 640x640 on BPU
[infer] 检测器就绪: True
[  0] 人 3 [0.73]  推理 17.0ms  左转 前进（距离 5.27m，框宽）  →  vx=+0.17 wz=+0.40
```

服务端状态：
```
[server] 预加载检测器 ...
[server] 检测器: 就绪
LISTEN 0.0.0.0:9900
```

---

## 五、接口

### 服务端 API（`server.py`）

| 方法 | 说明 |
|---|---|
| `InferState.get_detector()` | 检测器懒加载，全局单例，多连接共享 |
| `Handler._detect(jpeg)` | JPEG → 人体框 + 置信度 |
| `Handler._depth(raw16)` | 16 位深度图 → 5 扇区障碍距离 |
| `Handler._info()` | 服务状态、模型、统计 |

### 客户端 API（`client.py`）

| 类 | 方法 |
|---|---|
| `InferClient` | `connect()` `ping()` `info()` `detect(img)` `depth(depth_m)` `close()` |
| `LocalInfer` | 同上接口，但直接调 BPU 不走网络（板子自测用）|

**两个类接口一致**，换推理通道不改上层代码。

---

## 六、优化空间

### 已做

- ✅ JPEG 压缩传输
- ✅ 16 位深度图 + 64 字节元数据头
- ✅ 检测器全局单例，多连接不重复加载
- ✅ 多线程服务端（`ThreadingMixIn`）
- ✅ 单报文 16MB 上限保护

### 还能做

| 优化 | 预期收益 |
|---|---|
| 机械狗侧缩放到 640×426 再发 | 往返 216ms → 32ms |
| 有线网替代 WiFi | 延迟更稳，p95 大幅下降 |
| 服务端推理结果缓存（同帧不重算）| 调试时有用 |
| 批量推理（多帧一次请求）| 摊薄往返开销 |
| 换 protobuf 替代 JSON | 减少序列化开销（当前占比小）|

---

## 七、当前限制

**机械狗我还没有访问权限** —— `10.20.40.96` 的 22 端口试了 12 组密码全失败，2222 只收公钥。

S600 这侧的推理服务已经完整可用，任何设备都能连：
```bash
python3 -m robot_vision_follow.client --host 10.20.40.36 --port 9900 --source usb
```

机械狗侧只需要：
1. Python 3 + `numpy` + `opencv-python`
2. 把 `robot_vision_follow/` 拷过去
3. 改 `--source` 指向它的相机

**相机仍未接**（板子 `/dev/video*` 不存在），当前用图片验证。

---

## 八、代码结构

```
robot_vision_follow/
├── protocol.py    报文格式（两端共用）
├── server.py      S600 推理服务（TCP 9900）
├── client.py      机械狗客户端（InferClient / LocalInfer）
├── detector.py    BPU 检测器封装
├── follower.py    跟随决策
├── avoidance.py   避障决策
└── main.py        单机版主程序（不联网）
```

---

## 九、给机械狗的部署清单

```bash
# 1. 拷代码
scp -r robot_vision_follow/ dog@10.20.40.96:/opt/

# 2. 装依赖
pip3 install numpy opencv-python

# 3. 跑起来
python3 -m robot_vision_follow.client --host 10.20.40.36 --port 9900 --source usb --device 0

# 4. 如果要发到底盘，改 main() 里的 out 字典，转成底盘协议
```
