# robot_touch —— 电子皮肤交互闭环

触摸信号 → 决策 → 表情切换 + 动作执行。**一天开发完成，已在 RDK S600 上跑通。**

传感器是模拟的，但**决策、表情显示、动作执行的代码都是真的**。接上真实电子皮肤只需要换传感器实现，上层不用改。

---

## 一、跑起来

```bash
# 板子上（已部署到 /tmp/robot_touch）
cd /tmp/robot_touch
./run.sh                      # 全屏 + 自动脚本演示
./run.sh --mode stdin         # 键盘敲触摸事件，SSH 里调试
./run.sh --windowed           # 窗口模式
./run.sh --no-display         # 不显示表情，只看日志
./run.sh --real-gpio 3 5 7    # 接真实电子皮肤（BOARD 编码引脚）
```

`run.sh` 会自动注入 Wayland 环境变量——SSH 进来是 tty 会话，没有 `WAYLAND_DISPLAY` 表情窗口起不来。

### 实际运行输出

```
显示环境: XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-0
[display] 表情窗口已启动
[motion] 动作执行器（模拟模式）已启动
[sensor] 模拟模式: auto
--------------------------------------------------------------
[20:13:44] head   松开  按住 0.12s
    决策: 表情→happy 动作→nod   [head 轻触]
[motion] -> nod_down    hip=0.0 knee=0.0 ankle=0.0 neck=28.0 arm=0.0
[emotion] -> happy
[motion] -> stand       hip=0.0 knee=0.0 ankle=0.0 neck=0.0 arm=0.0
[20:13:49] back   长按  按住 1.60s
    决策: 表情→shy 动作→crouch   [back 长按 1.6s]
[motion] -> crouch      hip=-55.0 knee=95.0 ankle=-40.0 neck=10.0 arm=0.0
[emotion] -> shy
```

---

## 二、8 种表情

矢量绘制，不依赖图片素材。表情参数化，可以平滑插值过渡（带自动眨眼）。

| 表情 | 特征 |
|---|---|
| `neutral` | 睁眼 + 平嘴（默认待机）|
| `happy` | 眯眼 + 上扬嘴角 + 眼睛高光 |
| `surprised` | 大眼 + 挑眉 + 张嘴 |
| `shy` | 眼睛半闭看下方 + 腮红 |
| `relaxed` | 闭眼弧线 + 浅腮红 |
| `curious` | 大眼 + 挑眉 + 瞳孔偏移 |
| `sleepy` | 眯眼 + 皱眉 + 微张嘴 |
| `sad` | 皱眉 + 眼泪 + 下撇嘴 |

预览图：

```bash
python3 -m robot_touch.render_faces --out /tmp/faces --sheet
```

---

## 三、交互规则

### 部位 → 表情 + 动作

| 触摸部位 | 通道 | 轻触表情 | 轻触动作 |
|---|---|---|---|
| 头部 | 0 | happy | nod（点头）|
| 背部 | 1 | relaxed | crouch（蹲下）|
| 手 | 2 | curious | wave（挥手）|
| 肚子 | 3 | surprised | wiggle（摇摆）|

### 触摸方式覆盖

| 方式 | 判定 | 表情 | 动作 |
|---|---|---|---|
| 轻触 | 按住 < 1.5s | 按部位 | 按部位 |
| **长按** | 按住 ≥ 1.5s | **shy** | **crouch** |
| **连触** | 相邻两次松开间隔 ≤ 0.35s | **surprised** | 无 |

### 保护机制

- **动作冷却 2.0s** —— 连触时不会反复蹲起
- **表情最短保持 0.6s** —— 避免抖动导致闪烁
- **GPIO 消抖 180ms** —— 真实传感器信号会抖

---

## 四、代码结构

```
robot_touch/
├── events.py           TouchEvent / TouchKind 数据契约
├── sim_sensor.py       模拟电子皮肤（auto / random / stdin 三种模式）
├── brain.py            决策状态机（规则，可调 Policy）
├── emotion_display.py  全屏表情窗口（cairo 矢量绘制 + 插值过渡）
├── motion.py           动作执行（关键帧序列，当前模拟）
├── main.py             主程序 + RealGpioSkin（真实 GPIO 输入）
├── render_faces.py     渲染表情预览图
└── run.sh              一键启动（注入图形环境）
```

**分层的好处**：换真实传感器只改 `main.py` 里的传感器选择，`brain.py` / `emotion_display.py` / `motion.py` 一行不用动。

---

## 五、接真实电子皮肤

### 硬件

S600 是 **30pin 版本**（`is_s600_30pin=True`），引脚用 BOARD 编码。

```
电子皮肤 OUT  →  S600 GPIO 引脚（3.3V 逻辑）
电子皮肤 VCC  →  3.3V
电子皮肤 GND  →  GND
```

⚠️ **板子没有 ADC**。数字输出的触摸模块（TTP223 等）可以直接接；模拟输出的（FSR 压力传感器）需要外接 ADC。

### 软件

```bash
# 引脚号按实际接线改，顺序对应通道 0/1/2
./run.sh --real-gpio 3 5 7
```

`RealGpioSkin` 已经写好（`main.py`），用 `Hobot.GPIO` 的 `add_event_detect` 双边沿中断 + 180ms 消抖。

### 板端现成参考

```
/app/40pin_samples/button_interrupt.py   GPIO 边沿中断
/app/40pin_samples/button_event.py       事件检测
/app/40pin_samples/simple_input.py       轮询读输入
```

---

## 六、接真实关节

`motion.py` 的动作定义成关键帧序列：

```python
ACTIONS = {
    "crouch": [("crouch", 0.0)],
    "nod":    [("nod_down", 0.18), ("stand", 0.0)],
    "wave":   [("arm_up", 0.25), ("arm_wave", 0.25), ("arm_up", 0.25), ("stand", 0.0)],
    "wiggle": [("lean_left", 0.2), ("lean_right", 0.2), ("lean_left", 0.2), ("stand", 0.0)],
}

JOINT_POSE = {
    "stand":  {"hip": 0.0, "knee": 0.0, "ankle": 0.0, "neck": 0.0, "arm": 0.0},
    "crouch": {"hip": -55.0, "knee": 95.0, "ankle": -40.0, "neck": 10.0, "arm": 0.0},
    ...
}
```

**接入步骤**：
1. 确认机器人构型（轮式/足式、关节数、型号）
2. 改 `JOINT_POSE` 里的关节名和角度
3. 实现 `MotionExecutor._execute_real()`（串口舵机 / CAN / 步进电机）

**如果是轮式底盘**（没有腿），"蹲下/起立"改成：
- 升降云台下降
- 车身俯仰
- 机械臂姿态变化
- 或纯表情 + 语音反馈

---

## 七、调参

改 `brain.py` 的 `Policy`：

```python
Policy(
    emotion_by_zone={"head": "happy", "back": "relaxed", ...},
    emotion_override={TouchKind.LONG_PRESS: "shy", TouchKind.DOUBLE: "surprised"},
    action_by_zone={"head": "nod", "back": "crouch", ...},
    long_press_action="crouch",
    action_cooldown=2.0,      # 动作冷却
    emotion_min_hold=0.6,     # 表情最短保持
    double_window=0.35,       # 连触判定窗口
)
```

改表情外观：`emotion_display.py` 的 `FACES` 字典，每个表情是 12 个参数的组合。

---

## 八、验证记录

| 项目 | 结果 |
|---|---|
| 本机决策链路（Windows）| 通过 |
| 板端决策链路（S600）| 通过 |
| 板端表情显示（Wayland）| 8 种表情全部切换成功 |
| 板端完整闭环 | 触摸 → 决策 → 表情 + 动作 全部联动 |
| 冷却逻辑 | 0.5s 间隔的重复动作被正确拦截 |
| 连触识别 | 0.3s 间隔识别为 `DOUBLE`，只换表情不动 |

### 修过的 bug

1. **连触窗口误判** —— 原来按「按下到按下」算间隔，改成「松开到松开」，真人连触时按下时刻反而可能间隔较长
2. **连触不清空状态** —— 第三次触摸又被判成连触，现在连触后清空记录
3. **总览图只画最后一个表情** —— `painter.paint()` 内部用 `ctx.paint()` 铺背景会重置整个画布，改成每个表情渲染到独立 surface 再贴

---

## 九、下一步

- [ ] 接真实电子皮肤（需要硬件）
- [ ] 接真实关节（需要确认机器人构型）
- [ ] 视觉跟随联动（需要相机 + `body_tracking`）
- [ ] 语音反馈（板子有 `hobot_tts`）
