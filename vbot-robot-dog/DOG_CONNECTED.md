# 机器狗连接状态（2026-12-06 更新）

## 一、连接方式变更：IP 换了

机器狗现在连的是**笔记本热点**（不再是之前的 `10.20.40.x` 局域网）。

| 项目 | 值 |
|---|---|
| **当前 IP** | **`192.168.43.7`**（热点网段，MAC `2c:f8:ec:7c:2b:bf`）|
| 旧 IP | `10.20.40.96`（已失效）|
| 本机热点 IP | `192.168.43.4`（LAPTOP-FFLV04IT）|
| ping | 3/3 通，平均 264ms（热点延迟较高）|
| SSH 端口 | 22 开放 |

**已做的更新**：
- `~/.ssh/config` 的 `Host dog` → `HostName 192.168.43.7`（备份在 `~/.ssh/config.bak_dog`）
- moss 设备 `vbot-dog` 重新注册为 `vbot@192.168.43.7:22`

```bash
ssh dog                     # 免密，已通
```

## 二、身份确认（与旧记录完全一致）

| 项目 | 值 |
|---|---|
| 主机名 | `ubuntu` |
| 板型 | **VitaDynamics vita01 c_mbbm1.0** |
| 系统 | Ubuntu 22.04.5 LTS |
| 内核 | `6.1.158-rt58-DR-v5.0.23-2609231141-g52fa3a-dirty` |
| CPU | Cortex-A78AE **6 核** aarch64 |
| 内存 | 8.5 GiB（可用 6.2）|
| 账号 | `vbot` / `vbot`（免密 sudo）|
| 电池 | **89%**，SOH 97%，44800 mV，-840 mA |
| uptime | 9h 59m，load 14.24 |

## 三、ROS 环境（活着，40+ 话题在线）

环境加载（`/tmp/dog_env.sh` 仍在，313 字节）：
```bash
source /tmp/dog_env.sh
```

内容：
```bash
export PATH="/opt/vita/aorta/bin:$PATH"
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
```

> **注意**：`moss device fleet robotics` 报 "none detected" 是**误报**——它只查 `/opt/ros` 和
> `/opt/tros`，而机器狗的 ROS 在 **`/opt/vita/ros/humble`**。直接 ssh 进去 `ros2 topic list` 正常。

## 四、实测有数据的话题

| 话题 | 状态 |
|---|---|
| `/locomotion/status` | ✅ 有数据（14 行）|
| `/bms_state` | ✅ 有数据（85 行，含电压/电流/SOC/SOH/温度）|
| `/imu_raw` | ✅ 有数据（49 行）|
| `/locomotion/head_status` | ✅ 有数据（10 行）|
| `/odometry` | ❌ 无数据（可能需定位/建图模块）|
| `/uwb/head_touch` | ❌ 无数据（**头部触摸话题当前不在线**）|

## 五、完整话题清单（40 个）

```
/aorta_bridge/diagnostics      /audio/play_pcm            /audio/uwb_adpcm_segment
/bms_state                     /display_node/status       /function/stereo_tag_detection
/gnss/fix                      /gnss/fusion               /gnss/fusion_extra
/grid_map/compressed           /image_left_raw/h265       /image_left_raw/h265_half
/image_left_raw/h265_quarter   /image_left_raw/h265_undistort
/image_right_raw/h265          /image_right_raw/h265_half /image_right_raw/h265_quarter
/imu_raw                       /joy                       /lidar_diagnostic_status
/lidar_imu                     /lidar_packets             /lidar_points
/light/ear_modulation          /locomotion/action_report  /locomotion/body/task_report
/locomotion/body_action_status /locomotion/event          /locomotion/head/task_report
/locomotion/head_status        /locomotion/status         /odometry
/ota_version                   /parameter_events          /perception/detections2d
/perception/poses              /raw_audio_dump            /rcp/trace
/rosout                        /servo/status
```

**新发现（比旧记录多）**：
- **激光雷达**：`/lidar_points`、`/lidar_packets`、`/lidar_imu`、`/lidar_diagnostic_status`
- **栅格地图**：`/grid_map/compressed`
- **双目深度**：`/function/stereo_tag_detection`、`/image_*_undistort`
- **已有感知输出**：`/perception/detections2d`、`/perception/poses`
- **音频**：`/audio/play_pcm`、`/raw_audio_dump`
- **GNSS 融合**：`/gnss/fusion`、`/gnss/fusion_extra`

## 六、服务接口（已确认类型）

| 服务 | 类型 | 用途 |
|---|---|---|
| `/display_node/play_emotion` | **`peripheral_msgs/srv/PlayEmotion`** | 播放表情 |
| `/display_node/get_supported_emotions` | **`peripheral_msgs/srv/GetSupportedEmotions`** | 表情列表 |
| `/display_node/display_imgs` | — | 显示图片 |
| `/locomotion/control_enable` | **`std_srvs/srv/SetBool`** | 使能控制 |
| `/locomotion/runtime_control` | — | 运行时控制 |
| `/locomotion/set_run_mode` | — | 运行模式 |
| `/function/following` | — | 官方跟随 |
| `/function_input` | — | 功能输入 |
| `/light_node/control` / `gradient` / `status` | — | 耳灯 |
| `/speech_control` | — | 语音 |

> `/locomotion/head_action` 和 `/locomotion/lowlevel_action` **当前不在服务列表**（旧记录里有，
> 可能是版本差异或需要先进入特定模式）。

## 七、相机说明

`moss device fleet cameras` 报 none detected —— 因为它查 `/sys/class/video4linux`，
而机器狗的相机走 **H265 编码话题**（`/image_left_raw/h265` 等），不注册为 v4l2 设备。
这是正常的，相机数据要从 ROS 话题取。

## 八、相关文件

| 资源 | 位置 |
|---|---|
| 旧完整记录 | `DEVICES_READY.md`、`BOARD_RECON.md`、`robot_dog/README.md` |
| moss CLI 参考 | `MOSS_CLI_REFERENCE.md` |
| SDK | `github.com/VitaDynamics/vbot-lab`（branch `release/V1.6.0`）|
| 社区 | `forum.vbot.cn` |
