# GPT 视觉大脑（percept/gpt_eyes.py）

让机器狗"看懂"站在它面前的人：逐帧理解左目画面 → 结构化意图 → 狗做表情 / 动作 / 说话。

## 架构

```
狗左目 MJPEG (8769/dog_stream) ──► gpt_eyes :8910 ──► VLM(gpt-6.2-sol, OpenDev 网关)
                                        │                    │
                                        │◄── JSON {person, gesture, expression, intent, say, confidence}
                                        ▼
                              狗对话层 :18767 /api/chat ──► 狗（表情 play_emotion / 动作 RCP / TTS）
                                        ▼
                     inspect 大屏 :8900 「GPT 视觉大脑」卡片（事件流实时显示）
```

## 启动

```powershell
# 1) 狗侧（已部署，狗重启用 _start_voice_dog.sh / dog_stream 重启）
# 2) 隧道（任选其一，断了重连）
ssh -N -L 18766:127.0.0.1:8766 dog     # state
ssh -N -L 18767:127.0.0.1:8767 dog     # 对话层
ssh -N -L 18769:127.0.0.1:8769 dog     # MJPEG
# 3) 视觉大脑
py -3 -u D:\视觉抓取\percept\gpt_eyes.py
# 4) 大屏
http://127.0.0.1:8900/
```

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 运行状态、帧数、调用数、错误 |
| GET | `/api/vision` | 最新理解 + 事件流（大屏每 1s 拉） |
| POST | `/api/control` | `{"action":"start"\|"stop"}` 启停自动理解 |
| POST | `/api/trigger` | 强制立即看一帧 |
| POST | `/api/mock` | 联调：直接给一个理解结果（默认只放表情/说话，运动需 `allow_motion:true`） |

## 理解 → 动作映射

| intent | 动作 |
|---|---|
| lie | 趴下（lowlevel_action mode=4） |
| stand | 站起 |
| greet | 打招呼（表情 SAY_HI=32） |
| happy | 开心（表情 HAPPY=20） |
| shy | 害羞（SHY=22） |
| high_five | 高五（34） |
| listen | 听我说话（21） |
| say | 狗复述这句话 |

手势兜底：wave→打招呼，peace/thumbs_up/smile→开心（需 confidence≥0.4）。

## 安全与节流

- 运动类 intent（趴下/站起）要求 `confidence ≥ 0.55`，且默认 mock 不放行。
- 同一动作 12s 冷却；画面无变化时改为 15s 心跳，变化才送 VLM（省 token）。
- 每次真实调用约 5.2k 输入 token（1 张 480×270 JPEG + 提示词），延迟 3–9s（与模型负载有关）。

## 已知限制

- VLM 对"举起的手机/门把手"等也可能判成"人"，置信度 0.4–0.6 时会误报；运动动作靠 0.55 门槛拦了一层。
- 延迟 3–9s，做不到"挥手立刻响应"；要更快得换本地识别（YOLO pose/关键点）或小模型。
- 狗趴着朝地面时画面基本看不到人，先让它站起来。

## 实测

- 动作链路：`POST /api/mock {"intent":"happy","say":"看到你啦"}` → 狗播 `mode=20` 表情 + 复述"看到你啦你好呀"（SUCCESS）。
- 真机逐帧：`/api/vision` 持续输出 person/gesture/intent、耗时 3.0–8.7s、事件落 `events.jsonl`。
