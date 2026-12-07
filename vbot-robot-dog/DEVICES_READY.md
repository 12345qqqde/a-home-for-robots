# 两台设备接管完成

时间：2026-12-05 20:47

---

## 一、设备清单

| | **S600 推理终端** | **机械狗** |
|---|---|---|
| IP | `10.20.40.36` | `10.20.40.96` |
| 主机名 | `drobot` | `ubuntu` |
| 板型 | D-Robotics RDK S600 MCB V1p0 | **VitaDynamics vita01 c_mbbm1.0** |
| 系统 | RDK OS 5.1.1 | Ubuntu 22.04.5 LTS |
| CPU | 18 核 A78AE | 6 核 A78AE |
| 内存 | 23.6 GiB（空闲 20.8）| 8.5 GiB（空闲 6.3）|
| BPU | 4 簇 560 TOPS | — |
| 账号 | `sunrise` / `sunrise` | **`vbot` / `vbot`** |
| SSH 别名 | `ssh rdk` | `ssh dog` |

**机械狗是维他动力 Vbot 超能机器狗 DEV 极客版**，SDK 在 `github.com/VitaDynamics/vbot-lab`。

---

## 二、moss CLI 已装好

```bash
cd D:/视觉抓取/_moss
export MSYS_NO_PATHCONV=1          # 必须！否则板端路径会被转成 D:\c\...
./node_modules/.bin/moss --version # moss v0.32.0
```

### 两台设备都已注册

```bash
./node_modules/.bin/moss device list
#   rdk-s600   sunrise@10.20.40.36:22  rdk    key:C:/Users/.../id_ed25519_rdk
#   vbot-dog   vbot@10.20.40.96:22     linux  key:C:/Users/.../id_ed25519_rdk
```

### 并行探测

```bash
./node_modules/.bin/moss device fleet info --devices rdk-s600,vbot-dog --concurrency 2
# outcome: all-pass (2/2 passed)
```

**踩坑**：`--key` 必须用 **Windows 绝对路径**（`C:/Users/...`），用 `~/.ssh/...` 会被 Git Bash 转成 `D:\c\Users\...` 报 ENOENT。

---

## 三、机械狗的控制接口（已摸清）

环境加载（**必须**，否则 aorta/ros2 找不到）：
```bash
export PATH="/opt/vita/aorta/bin:$PATH"
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
source /opt/vita/ros/humble/setup.bash
source /opt/vita/aorta/ros/local_setup.bash
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
```

已存在 `/tmp/dog_env.sh`，用 `source /tmp/dog_env.sh` 加载。

### 关键话题

| 话题 | 用途 |
|---|---|
| **`/locomotion/velocity_command`** | **速度控制（移动）** |
| **`/locomotion/joy`** | 摇杆控制 |
| `/locomotion/status` | 运动状态 |
| `/locomotion/body_action_status` | 动作状态 |
| `/locomotion/head_status` | 头部状态 |
| `/display_node/status` | 屏幕状态 |
| `/light/ear_modulation` | 耳灯 |
| **`/uwb/head_touch`** | **头部触摸（电子皮肤现成！）** |
| `/imu_raw` | IMU |
| `/image_left_raw/h265` | 左相机（H265）|
| `/image_right_raw/h265` | 右相机 |
| `/speech/asr_result` | 语音识别结果 |
| `/bms_state` | 电池 |
| `/gnss/fix` | 定位 |

### 关键服务

| 服务 | 用途 |
|---|---|
| **`/display_node/play_emotion`** | **播放表情** |
| `/display_node/get_supported_emotions` | 支持的表情列表 |
| `/display_node/display_imgs` | 显示图片 |
| **`/locomotion/head_action`** | **头部动作** |
| **`/locomotion/lowlevel_action`** | **底层动作（蹲下/起立）** |
| `/locomotion/control_enable` | 使能控制 |
| `/locomotion/set_run_mode` | 运行模式 |
| **`/function/following`** | **官方跟随功能** |
| `/light_node/control` | 耳灯控制 |
| `/speech/set_speak` | 语音播报 |
| `/get_jpeg_images` | 取 JPEG 图 |

---

## 四、重大发现

### 1. 机械狗自带触摸传感器

**`/uwb/head_touch`** —— 头部触摸话题现成存在。

我之前给你写的 `robot_touch` 电子皮肤交互系统（8 种表情 + 动作），**现在可以直接接到真实触摸信号上**，不用买传感器。

### 2. 机械狗自带双目相机

`/image_left_raw/h265` + `/image_right_raw/h265`，H265 编码。

**这解决了之前"板子没相机"的最大阻塞**——机械狗有相机，S600 有 BPU，正好是「机械狗采集 → S600 推理」的架构。

### 3. 官方已有跟随功能

`/function/following` —— 不用自己写跟随逻辑，可以直接调。

---

## 五、现在能做什么

### 操控机械狗

```bash
# 移动（需要先使能控制）
ssh dog 'source /tmp/dog_env.sh; aorta ...'
```

具体命令格式需要查 `aorta topic pub` 的用法和 schema。

### 表情切换

`/display_node/play_emotion` —— 我的 `robot_touch` 表情系统可以接这个真实接口，替代本地 GTK 窗口。

### 触摸交互闭环

```
/uwb/head_touch（真实触摸）
    → TouchBrain（我写的决策）
    → /display_node/play_emotion（真实表情）
    → /locomotion/lowlevel_action（真实动作）
```

**整条链路现在都是真实硬件了。**

### 视觉跟随

```
机械狗双目相机 → H265 → S600 BPU 推理 → 跟随决策 → /locomotion/velocity_command
```

---

## 六、下一步

1. **查 `aorta topic pub` / `service call` 的具体用法** —— 需要 REQUEST 的 schema
2. **验证 `/uwb/head_touch` 有数据** —— 摸一下狗头看有没有信号
3. **测试 `/display_node/play_emotion`** —— 切换表情
4. **把 `robot_touch` 接到真实接口** —— 替换模拟传感器和本地表情窗口
5. **接双目相机到 S600 推理链路** —— 替换之前用的测试图片

---

## 七、相关文档

| 资源 | 地址 |
|---|---|
| vbot-lab SDK | `github.com/VitaDynamics/vbot-lab`（branch `release/V1.6.0`）|
| 连接指南 | `docs/robots/quadruped-common/connection.md` |
| 设备环境 | `docs/getting-started/device-environment.md` |
| 开发者社区 | `forum.vbot.cn` |
| 工作坊文档 | `zhangshenyao.com/vbot-docs` |
| 技术支持 | `vbot-edu@vbot.cn` |
