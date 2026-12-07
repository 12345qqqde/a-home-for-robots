# 电子皮肤 + 视觉跟随 方案评估

评估时间：2026-12-05 20:10
硬件：RDK S600（`10.20.40.36`）+ 你手上的 Orbbec Gemini 335

---

## 一、核心结论

**这两个想法都不需要 VLA 训练。** 它们是**传感器输入 → 规则判断 → 动作/表情输出**，属于传统机器人控制逻辑，比 VLA 简单一个数量级。

| 想法 | 技术路线 | 难度 | 是否需训练 |
|---|---|---|---|
| 电子皮肤触碰 → 动作 + 表情 | GPIO 中断 → 状态机 → 舵机/屏幕 | 低 | ❌ 不需要 |
| 视觉识人 → 跟随 | YOLO 人体检测 → 距离估计 → 运动控制 | 中 | ❌ 不需要（用预置模型）|

**S600 板子的能力完全够，而且有现成轮子。**

---

## 二、板子实际接口（已实测）

### GPIO（电子皮肤的关键）

```
Hobot.GPIO 0.0.2，model = RDK_S600
board_id = 85136144  →  is_s600_30pin = True
```

**S600 是 30pin 版本**，支持 2 个 10-pin、1 个 12-pin、1 个 14-pin 自锁接口。

现成示例在 `/app/40pin_samples/`：

| 文件 | 用途 | 对你的价值 |
|---|---|---|
| `button_interrupt.py` | **GPIO 边沿中断** | ⭐ 电子皮肤直接用这个模式 |
| `button_event.py` | 事件检测 | ⭐ 同样适用 |
| `simple_input.py` | 轮询读输入 | 简单场景 |
| `button_led.py` | 按钮控 LED | 参考 |
| `test_i2c.py` / `test_serial.py` / `test_spi.py` | 通信接口 | 接复杂传感器用 |

### 其他接口

```
GPIO 芯片  8 组（gpiochip362/378/394/402/429/445/448/480，共 152 个引脚）
I2C        9 个（/dev/i2c-0..9）
SPI        /dev/spidev0.0
UART       8 个（/dev/ttyS0..7）
ADC        无独立 ADC（只有 hwmon 温度传感器）
```

⚠️ **板子没有 ADC**。如果电子皮肤输出模拟量，需要外接 ADC（I2C 型号如 ADS1115），或者用带数字输出的传感器。

### 显示（表情切换）

```
GNOME Display Manager 运行中（gdm.service active）
用户 sunrise 已登录 seat0 / tty2
有 /run/user/1000/{ICEauthority,bus,dbus-1,dconf}
```

**GNOME/Wayland 桌面在跑**，可以用全屏窗口显示表情图片/视频。

### 人体检测

```
/opt/tros/jazzy/lib/mono2d_body_detection/     ← 已预装
  ├── config/person_body.jpg
  ├── config/iou2_method_param.json
  └── yolo11n_pose_nashp_640x640_nv12.hbm      ← 人体姿态模型

预置检测模型：yolo11n_detect_nashp_640x640_nv12.hbm
```

**官方 `body_tracking` 小车人体跟随 App** 就是这套：
- 选距离最近的人（检测框宽度最大）作为跟随目标
- 远了前进靠近，保持人在正前方
- 代码：`github.com/D-Robotics/body_tracking`

---

## 三、想法一：电子皮肤 → 动作 + 表情

### 3.1 硬件选型（关键决策）

电子皮肤输出什么信号，决定了接法：

| 传感器类型 | 输出 | 接法 | 难度 |
|---|---|---|---|
| **压电/压阻开关式** | 数字高低电平 | GPIO 中断直接读 | ⭐ 最简单 |
| **电容触摸模块**（TTP223 等）| 数字高低电平 | GPIO 中断 | ⭐ 简单 |
| **FSR 压力传感器** | 模拟电压 | **需外接 ADC**（板子无 ADC）| ⭐⭐ 中 |
| **柔性压力阵列**（电子皮肤）| I2C/SPI 数字 | I2C 读寄存器 | ⭐⭐ 中 |
| **应变片 + 放大器** | 模拟电压 | 需外接 ADC | ⭐⭐⭐ |

**建议从数字输出开始**——先验证「碰到 → 触发 → 动作/表情」整条链路，再考虑要不要上高分辨率的连续压力感知。

### 3.2 软件架构

```
电子皮肤
    │ GPIO 边沿中断
    ▼
tactile_node（我写）
    │ 消抖 + 状态机（判断是"轻触"还是"长按"）
    │
    ├──► /robot/emotion  →  emotion_node → 屏幕表情切换
    └──► /robot/action   →  motion_node  →  舵机/关节（蹲下/起立）
```

**为什么用 ROS 2 节点**：板子已有 TROS，和 `robot_vision` 那套能复用；状态机可以直接用 `core/state_machine.py` 的设计。

### 3.3 表情切换怎么实现

**方案 A：全屏图片切换**（最简单，推荐先做）

```python
import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk

class EmotionDisplay(Gtk.Window):
    def __init__(self):
        super().__init__(title="emotion")
        self.fullscreen()
        self.img = Gtk.Image()
        self.add(self.img)
        self.emotions = {
            "happy": "/home/sunrise/emotions/happy.png",
            "surprised": "/home/sunrise/emotions/surprised.png",
            "sleepy": "/home/sunrise/emotions/sleepy.png",
        }
    def set_emotion(self, name):
        self.img.set_from_file(self.emotions[name])
```

**方案 B：GIF/视频动画** —— 表情更生动，用 `mpv --fullscreen --loop` 或 GStreamer 切换

**方案 C：自己画** —— 用 pygame 画矢量表情（眼睛、嘴巴参数化），可以做成连续变化的

### 3.4 动作执行（蹲下/起立）

这块**取决于你的机器人构型**，我需要你确认：

| 问题 | 为什么重要 |
|---|---|
| 机器人是轮式还是足式？ | 轮式没有"蹲下"概念，足式需要关节控制 |
| 有几个关节？什么型号？ | 决定控制协议（串口舵机 / CAN / 步进电机）|
| 关节控制器是什么？ | 决定通信方式（UART / CAN / I2C）|

**如果机器人没有腿**（轮式底盘），"蹲下/起立"可以改成：
- 升降云台/摄像头下降
- 车身俯仰（如果底盘支持）
- 机械臂的姿态变化
- 屏幕表情 + 语音反馈

### 3.5 实现要点

**GPIO 中断消抖**——电子皮肤信号会抖动：

```python
import Hobot.GPIO as GPIO
import time

TOUCH_PIN = 3  # BOARD 编码，按实际接线改
GPIO.setmode(GPIO.BOARD)
GPIO.setup(TOUCH_PIN, GPIO.IN)

last_touch = 0
DEBOUNCE_MS = 200

def on_touch(channel):
    global last_touch
    now = time.time() * 1000
    if now - last_touch < DEBOUNCE_MS:
        return          # 抖动，忽略
    last_touch = now
    print(f"touched on channel {channel}")

GPIO.add_event_detect(TOUCH_PIN, GPIO.RISING, callback=on_touch, bouncetime=200)
```

**触碰模式识别**：

| 模式 | 判定 | 响应 |
|---|---|---|
| 轻触一次 | 上升沿 + 短按 | 开心表情 + 轻微动作 |
| 连续轻触 | 300ms 内多次 | 惊讶/害羞表情 |
| 长按 | 上升沿后保持 >1s | 蹲下/坐下 |
| 松开 | 下降沿 | 起立/恢复 |

---

## 四、想法二：视觉识人 → 跟随

### 4.1 官方现成方案

**`body_tracking` 小车人体跟随**（TROS App）：

```bash
source /opt/tros/jazzy/setup.bash
cp -r /opt/tros/${TROS_DISTRO}/lib/mono2d_body_detection/config/ .
export CAM_TYPE=usb        # 或 mipi
ros2 launch body_tracking body_tracking_without_gesture.launch.py
```

浏览器看结果：`http://10.20.40.36:8000`

**它做什么**：MIPI/USB 采集 → 人体检测 + 跟踪 → 跟随策略 → 发布控制指令。选检测框最宽（最近）的人作为目标。

### 4.2 相机问题（当前最大阻塞）

板子**没有相机**：

```
/dev/video*             → 不存在
/sys/class/video4linux/ → 空
```

三个选择：

| 方案 | 优点 | 缺点 |
|---|---|---|
| **USB 摄像头** | 即插即用，`hobot_usb_cam` 插件现成 | 画质/帧率一般 |
| **MIPI 相机** | 性能最好，官方主推 | 需确认型号和排线 |
| **Orbbec Gemini 335** | 你已经有，有深度信息 | 需装 arm64 版 `pyorbbecsdk2` 或交叉编译 ROS 2 wrapper |

### 4.3 跟随策略设计

```
人体检测（YOLO11n detect/pose）
    │ 框坐标 + 置信度
    ▼
目标选择：最近的人 / 指定 ID / 锁定后不切换
    │
    ├─► 水平偏差 → 转向（angular.z）
    └─► 距离     → 前进/后退（linear.x）
```

**距离估计两种方式**：

| 方式 | 原理 | 精度 | 依赖 |
|---|---|---|---|
| 检测框宽度 | 框越宽人越近 | 粗（受姿态影响）| 单目相机即可 |
| **深度图** | 直接读距离 | **准** | 需要深度相机（Gemini 335 有）|

**用 Gemini 335 的价值就在这里**——双目深度直接给距离，跟随更稳。

### 4.4 姿态识别（可选增强）

预置了 `yolo11n_pose_nashp` 姿态模型，可以做：
- 识别"举手"→ 机器人停下
- 识别"蹲下"→ 机器人也蹲
- 识别"挥手"→ 回应表情

**这个和想法一能联动**：人做手势 + 触摸电子皮肤 → 双重交互。

---

## 五、两个想法的联动设计

```
        ┌──────────────┐
        │ 视觉（相机）  │
        │ YOLO 人体检测 │
        └──────┬───────┘
               │ 人在哪 / 做什么手势
               ▼
        ┌──────────────┐      ┌──────────────┐
        │   决策状态机   │◄────►│ 电子皮肤      │
        │              │      │ GPIO 中断     │
        └──────┬───────┘      └──────────────┘
               │
        ┌──────┴───────┐
        ▼              ▼
   ┌─────────┐   ┌─────────┐
   │ 运动控制 │   │ 表情显示 │
   │ 跟随/蹲起│   │ 全屏窗口 │
   └─────────┘   └─────────┘
```

**典型交互场景**：

| 输入 | 机器人响应 |
|---|---|
| 摸头（电子皮肤）| 开心表情 + 轻微点头 |
| 长按（电子皮肤）| 蹲下 + 害羞表情 |
| 人走远（视觉）| 跟随靠近 |
| 人挥手（姿态）| 挥手回应 + 眨眼表情 |
| 人蹲下（姿态）| 也蹲下 + 好奇表情 |

---

## 六、实施路线（建议分三步）

### 第一步：电子皮肤最小验证（1-2 天）

**目标**：手碰传感器 → 屏幕表情切换

1. 准备一个数字输出的触摸传感器（TTP223 模块最简单，三根线：VCC/GND/OUT）
2. 接到 S600 的 GPIO（30pin 接口）
3. 跑通改自 `/app/40pin_samples/button_interrupt.py` 的版本
4. 写 `emotion_node`：全屏 GTK 窗口，切换表情图片

**不需要相机、不需要机械臂**，纯软件验证。

### 第二步：视觉跟随（2-3 天）

**目标**：相机看到人 → 跟着走

1. 插 USB 摄像头（或接 Gemini 335）
2. 跑 `body_tracking` 官方 App，确认能检测到人
3. 改成自己的节点：发布 `/cmd_vel` 控制底盘

**这一步需要相机**，是当前阻塞点。

### 第三步：动作执行 + 联动（3-5 天）

**目标**：完整的触碰→动作→表情闭环

1. 确认机器人构型和关节协议
2. 写 `motion_node`：蹲下/起立动作序列
3. 写决策状态机：融合触摸 + 视觉输入

---

## 七、我需要你确认的

| 问题 | 影响 |
|---|---|
| **机器人是轮式还是足式？** | 决定"蹲下/起立"是否可行 |
| **有几个关节、什么型号？** | 决定动作控制协议 |
| **电子皮肤输出什么信号？** | 数字量（直接 GPIO）/ 模拟量（需外接 ADC）/ I2C |
| **有 USB 摄像头吗？** | 视觉跟随的前提 |
| **表情素材有吗？** | 没有我可以自己画矢量表情 |
| **屏幕是接在板子上吗？** | 确认显示输出可用 |

---

## 八、结论

| 项目 | 结论 |
|---|---|
| 需要 VLA 训练吗 | ❌ 完全不需要，是规则触发逻辑 |
| S600 够用吗 | ✅ GPIO 中断 + 人体检测 + 显示输出都现成 |
| 有现成轮子吗 | ✅ `/app/40pin_samples/button_interrupt.py` + `body_tracking` App |
| 最大阻塞 | 相机（板子无相机）+ 机器人构型未知 |
| 建议先做 | 电子皮肤最小验证——不需要相机，1-2 天能出效果 |

**建议从第一步开始**：先用最简单的触摸模块验证「碰到 → 表情切换」，这个链路完全不依赖相机和机械臂，能最快看到效果。跑通之后再接视觉和动作。

告诉我机器人的构型（轮式/足式、关节型号）和电子皮肤的类型，我就能开始写代码了。
