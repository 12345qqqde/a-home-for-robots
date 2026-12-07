# robot_dog —— GPT-6.1-sol 驱动，严格按官方 vbot-lab 契约实现

> 所有接口、字段、下发方式**严格对齐官方文档**（vbot-lab + zhangzhenyao.com/vbot-docs），不做自定义实现。

## 一、最重要的两条官方纠正

### 1. `aorta topic` 没有 `pub`

```
aorta topic <list|echo|hz|bw|info>     # 只有只读子命令
```

**指令只能通过 `aorta action send` 下发**，官方两段式：

```bash
aorta action send --non-blocking --json @goal.json /rcp/execute_task   # → Goal ID + Goal Secret
aorta action wait --goal-id <id> --goal-secret <secret> --timeout 40 /rcp/execute_task
```

官方语义：**受理 ≠ 完成**，必须按 goal 追终态。

### 2. 充电中官方 RCP 拒绝一切机身运动

```
Status: ABORTED   Reply code: HANDLER_ERROR
{"error":"Cannot execute body movement while the charger is connected",
 "error_category_str":"ADMISSION_CHARGING_BLOCKED",
 "taskError":{"code":"rcp.admission.charging_blocked"}}
```

`/bms_state` 字段：`is_charger_connected`、`soc_percent`、`charge_state`、`cycles`

**运动前必须先查 `is_charger_connected`，为 true 时只能做表情/耳灯/语音/扫描。**

## 二、官方运动接口

| 需求 | 预设 | 必填 template_args |
|---|---|---|
| 平移 | `atom/move_param.json` | `task_id`、`base_action_task`、`distance_m`（正数）、`tts` |
| 转向 | `atom/rotate_param.json` | `task_id`、`angle_rad`、`tts` |
| 站起 | `/locomotion/set_run_mode` | `mode=MANUAL(0)`、`target_state=1`、`traction_user_param.is_user_param=false` |
| 趴下 | `/locomotion/lowlevel_action` | `mode=SAFE_LAYDOWN_SEQUENCE(4)` |
| 语音 | `/speech/set_speak` | `target_state=1`、`mode`(0音效/1TTS)、`human_language_text` |
| 表情 | `/display_node/play_emotion` | `mode`（表情 ID）、`duration_ms` |
| 耳灯 | `/light_node/control` | `mode`、`r/g/b`、`brightness`、`duration_ms` |

`base_action_task` 取值：`base_action.MOVE_FORWARD / MOVE_BACKWARD / MOVE_LEFT / MOVE_RIGHT`

## 三、GPT-6.1-sol 同步的官方契约

SYSTEM_PROMPT 里写明设备真实能力、RCP 硬约束、动作集、安全规则。实测 LLM 完全遵守：

```
[观测]
姿态: STANDING
⚠️ 正在充电（is_charger_connected=true）—— 官方 RCP 禁止一切机身运动
电量 22.0%
雷达 5 扇区: 左远=0.71 左=0.72 正前=1.27 右=0.8 右远=0.35

[规划] "充电连接期间禁止机身运动，且当前未检测到人，应先请用户断开充电器"
  → speak: "我现在正在充电，暂时不能移动。请先断开充电器，
            之后我会确认前方安全，再向前走一米，并在看到大家后打招呼。"
  ✅ 播报成功
```

## 四、感知（官方字段）

| 项 | 来源 | 说明 |
|---|---|---|
| 雷达 | `/lidar_points` | 16 线 5Hz，`point_stride=26`，x/y/z/intensity/ring/timestamp |
| 相机 | `/get_jpeg_images` | `{"request":[{"channel_id":0/1,"width","height","quality","undistort"}]}`，响应 `data` 是**字节数组** |
| 人体检测 | S600 BPU (TCP 9900) | 1920×1080 检出率最高 |
| 姿态 | `/locomotion/status` | `posture` / `motion` / `current_action` / `heartbeat_seq` |
| 电池 | `/bms_state` | 见上 |

## 五、空间记忆与回流

每次运动后记录 `Waypoint(x, y, yaw, sectors, action)`；`env_changes()` 用相邻路点雷达快照对比（>0.3m 算显著）；`backtrack_plan()` 沿路点原路返回，自动拆成 ≤0.8rad / ≤1.5m 的小步，遇避障拦截即停。

## 六、跑

```bash
# 机械狗上
cd /tmp/robot_dog && export PYTHONPATH=.
export OPENDEV_KEY="..."

python3 -m robot_dog.autonomy --goal "向前走一米" --max-steps 3
python3 -m robot_dog.autonomy --goal "..." --dry-run       # 只规划不执行
python3 -m robot_dog.lidar --frames 3                      # 只测雷达
```

## 七、已知限制

| 项 | 现状 |
|---|---|
| 机身运动 | **充电中全部被拒**，需断开充电器 |
| 雷达服务 | `lidar.service` 是 disabled，`WantedBy=sensor_normal.target`；被 `vita_slam` 拉起。**不要在机器狗上跑 nmcli**（会让 vanjee 节点崩）。恢复靠重启或 Vbot App 开建图导航 |
| 无线网卡 | 机械狗无独立无线网卡，WiFi 由内部模组+App 配网，命令行改不了 |
