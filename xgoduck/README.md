# xgoduck · 一句话指挥三台机器人

**鸭子（Arduino UNO Q）当嘴和眼睛，RDK S100P 当大脑，一句话调度机械臂、X5 和机器狗。**

> 演示视频：`docs/media/demo.mp4`（待补，链接见下方「演示」）

---

## 1. 作品简介

本作品把一台带麦克风、摄像头和舵机的小鸭子做成**统一的语音入口**，把算力放在 RDK S100P 上，
由 S100P 统一调度三台异构设备：

| 说给鸭子听 | 实际执行 |
|---|---|
| 「小蝎点头」 | RDK X5「小蝎」的身体服务 |
| 「小狗站起来」 | RDK S600 上的 Vbot 机器狗 |
| 「让机械臂所有关节到 90 度」 | 松灵 Piper 机械臂（CAN） |
| 「小鸭坐下」 | 鸭子自己的舵机 |

核心难点不是「让某个设备动」，而是**多设备口令不串台**：
早期版本里「小蝎坐下」会被鸭子自己执行、「小狗站起来」会被鸭子的起立动作抢走。
本仓库把路由做成显式的优先级链，并用真实设备逐条回归验证。

## 2. 演示

| 内容 | 位置 |
|---|---|
| 演示视频 | `docs/media/demo.mp4`（**待补**） |
| 现场截图 | `docs/media/`（**待补**） |
| 语音口令与路由矩阵 | 见第 6 节 |

## 3. 系统架构

```
              ┌──────────────────────────────┐
              │  鸭子 Arduino UNO Q          │
              │  麦克风 / 喇叭 / 摄像头 / 舵机 │
              │  FastAPI :9527  媒体 :9528    │
              └───────┬──────────────▲───────┘
        音频流 / 指令  │              │  HTTP 指令 + TTS 音频
                      ▼              │
              ┌──────────────────────────────┐
              │  RDK S100P（大脑）            │
              │  dialog.py   会话/唤醒/编排    │
              │  duck_voice.py  ASR + TTS     │
              │  arm_ctl.py    口令路由 + 机械臂│
              │  vision_ctl.py 视觉闭环        │
              │  x5_ctl.py / duckctl.py       │
              └───┬────────────┬──────────┬──┘
                  │ CAN can0   │ TCP      │ HTTP :8765
                  ▼            ▼          ▼
            松灵 Piper 机械臂   RDK X5 小蝎   RDK S600 Vbot 机器狗
```

数据流：**鸭子麦克风 → S100P 识别 → 口令路由命中则直接执行（不绕 LLM）→ 未命中才交给 LLM → TTS 回鸭子喇叭。**

## 4. 硬件清单（实测型号）

| 角色 | 型号 | 接口 | 备注 |
|---|---|---|---|
| 大脑 | **D-Robotics RDK S100P V1P1** | — | `cat /proc/device-tree/model` |
| 语音入口 | Arduino UNO Q（鸭子） | HTTP 9527 / 9528 | 自带 FastAPI 运行时 |
| 机械臂 | 松灵 Piper | CAN `can0` | `piper_sdk` `C_PiperInterface_V2` |
| 身体 | RDK X5「小蝎」 | TCP 9100(TTS) / 9101(身体) | |
| 机器狗 | RDK S600「Vbot」 | HTTP 8765 | 面板标题：机器狗本体 / 3D 点云 / 双目 |

## 5. 软件环境（实测版本）

| 项 | 版本 |
|---|---|
| 系统 | RDK OS **4.0.5-Beta** |
| 内核 | `6.1.158-rt58-DR-4.0.5-2605072025-g7bb74b-gd7fa6f`（实时） |
| Python | 3.10.12 |
| 语音识别 | `vosk 0.3.45`、`sherpa-onnx 2.0.3` |
| 语音合成 | `edge-tts 7.4.2`、`piper-tts 1.9.0` |
| 视觉 | `opencv-python 4.11.0.86`、`onnxruntime 1.23.2`、`numpy 1.26.4` |
| 机械臂 | `piper_sdk 0.6.2` |

完整依赖见 `requirements.txt`。

## 6. 语音口令与路由矩阵

`arm_ctl.handle_text()` 的判定顺序（先命中先执行，互不串台）：

```
X5 小蝎  →  小狗(S600)  →  全局急停  →  小鸭本体  →  机械臂
```

| 口令 | 目标 | 实现 |
|---|---|---|
| 小蝎点头 / 小蝎往前走 | X5 | `x5_ctl.py` TCP 9101 |
| 小狗站起来 / 趴下 / 叫一声 / 停下 | S600 机器狗 | `POST /api/action`、`/api/estop` |
| 小狗前进 / 后退 / 往左 / 往右（可带「几米」） | S600 机器狗 | 按当前位姿换算目标点 → `POST /api/mission` |
| 小狗去 A / 去 B | S600 机器狗 | 命名航点 → `POST /api/mission` |
| 小狗跟着我 / 跟随 / 跟上 | S600 机器狗 | 鸭子侧跟随循环：每 2 s 读人坐标，到点续派 mission |
| 小狗眼前看到什么 / 能看到吗 | S600 机器狗 | `dog_view.py` 取图 + 板载检测 + 感知数据回退 |
| 停 / 别动 | 鸭子 + 机械臂 | 全局急停分支 |
| 小鸭坐下 / 站起来 / 点头 / 摇头 / 张嘴 | 鸭子本体 | `duckctl.py` → 9527 |
| 让机械臂所有关节到 90 度 / 打招呼 / 跳舞 | 机械臂 | CAN `can0` |
| 其他 | LLM 闲聊 | OpenAI 兼容接口 |

**全局「停」的覆盖范围**：鸭子、机械臂、机器狗三路同时下发；任一路离线只静默跳过，不影响其它设备急停。
（实测输出：`停 -> 脚下的动作停了。 停了，原地保持住。`）

**路由回归结果（真实设备，逐条实测）**：
「小狗坐下」→ 落入狗分支并回复「这个动作我还没接」，不再被鸭子的坐下动作抢走。

## 7. 目录结构

```
.
├── dialog.py            会话主循环：唤醒、免唤醒、PTT、编排
├── duck_voice.py        ASR + TTS + 鸭子音频通道
├── arm_ctl.py           口令路由总入口 + 松灵机械臂控制
├── duckctl.py           鸭子 HTTP 指令封装（只用标准库）
├── x5_ctl.py            X5 小蝎控制层
├── voice_ctl.py         语音控制实验入口
├── asr_listen.py        ASR 采集（sherpa-onnx）
├── asr_stream.py        ASR 流式（vosk）
├── asr_sense.py         ASR 灵敏度实验
├── vision_ctl.py        视觉闭环：看画面 → 生成关节动作
├── vision_feasibility.py 视觉可行性评估
├── vision/              鸭子视觉跟随（BPU 检测 + MJPEG 取流）
├── voice_mcp/           HTTP 形态的 MCP 服务（物模型描述）
├── scripts/             模型下载与自检脚本
├── .env.example         配置模板
└── requirements.txt
```

## 8. 快速开始

### 8.1 安装

```bash
git clone <your-repo-url> xgoduck
cd xgoduck
python3 -m pip install -r requirements.txt
cp .env.example .env      # 填入真实 IP 与密钥
```

### 8.2 获取模型（约 1.3 GB，不入仓库）

```bash
bash scripts/download_models.sh
```

需要的模型目录（放在 `$XGDUCK_ROOT/models/`）：

| 目录 | 用途 |
|---|---|
| `vosk-model-small-cn-0.22` | 离线语音识别 |
| `sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17` | 多语种识别 |
| `vits-melo-tts-zh_en` | 离线合成 |
| `piper-zh` | 离线合成 |

视觉模型 `vision/models/`（约 13 MB）按 `vision/README.md` 说明放置。

### 8.3 运行

```bash
# 语音对话（带唤醒词「小鸭小鸭」）
python3 dialog.py

# 免唤醒，适合演示
python3 dialog.py --no-wake

# 嘈杂环境：按回车说话
python3 dialog.py --ptt

# 关闭机械臂控制
python3 dialog.py --no-arm
```

MCP 服务（可选）：

```bash
python3 -m voice_mcp.serve --port 8099 --duck $DUCK_HOST
```

### 8.4 不接设备的自检

```bash
python3 vision/selftest_follow.py          # 纯算法自检 13 项
python3 vision/test_offline_sources.py     # 网络层自检 14 项
python3 -c "import arm_ctl; print(arm_ctl.handle_text('小狗坐下'))"
```

## 9. 关键实现说明

- **机械臂不掉使能**：`EnablePiper()` 的返回值是「发之前」的状态，不可信。代码在使能后轮询真实使能状态，
  动作结束后保持使能，机械臂停在目标姿态而不是掉力。
- **口令不串台**：设备关键词按优先级显式匹配；说机械臂、小蝎、小狗时，鸭子本体分支主动让出。
- **视觉闭环**：视频从鸭子 MJPEG 拉取，在 S100P 上做 BPU 检测，再把关节动作发回。
  `vision/README.md` 记录的现场实测：640×480 @ 9.4 fps、BPU 推理 6 ms、主循环 20 Hz。
- **单实例锁**：`dialog.py` 用 `fcntl.flock` 锁 `/tmp/duck_dialog.lock`，第二个实例直接以退出码 3 退出，
  避免两个进程抢麦克风（开发中出过 409 Conflict）。
- **配置外置**：所有设备地址、模型路径都可用环境变量覆盖（`XGDUCK_ROOT` / `DUCK_HOST` / `X5_HOST` / `DOG_BASE`）。

## 10. 已知限制

- 机器狗目前由 S600 的 Vbot 服务承载，`/api/state` 返回的是 6×6 m 场景坐标；
  若换成真实四足，需要调整 `DOG_BASE` 与动作表。
- 语音链路依赖 Wi-Fi，热点信号弱时延时会明显升高（开发中实测到网关 RTT 达 1.3 s）。
- X5 与 S600 掉线时，口令只会返回「没通」，不会自动重连或告警，需要人工确认设备在线。
- 机器狗已支持 站起来 / 趴下 / 叫一声 / 表情 / 急停 / 状态查询，以及 前进 / 后退 / 左右移动 / 航点导航 / 跟随；「坐下」仍未在 S600 侧实现。
- 跟随的目标是仿真场景中的人（`/api/state` 的 `person` 坐标），不是真实人类；真机若有人体检测输出连续坐标，同一套跟随循环可直接复用。
- 机器狗视觉当前是仿真渲染画面，板载 YOLO 常检不出物体，因此「看到什么」实际回答的是场景几何（位置 / 朝向 / 最近障碍 / 左右空旷度），不是物体语义描述。

## 11. 许可证

MIT，见 `LICENSE`。
