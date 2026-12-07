# 一群机器人，一个家

DDC 2026 地瓜机器人开发者大会 · 黑客松参赛作品

家庭机器人今天各买各的、各算各的：一台机器人带一套算力，换一个场景就要换一台设备；单台能力边界由它的传感器和算力决定，鸭子没有雷达就进不了有台阶的屋子，机器狗不会说话就答不了人。这个仓库把三台异构本体接到同一套算力和同一套信息上，让它们互相借能力。

## 系统架构

| 角色 | 板卡 / 设备 | 承担的事 |
| --- | --- | --- |
| 家庭中枢 | RDK S600（64 GB） | 2×10GbE + 9 路 CAN 同时接入轮腿、四足、双足三类本体，统一用语义指令下发任务，常驻 7B 级多模态模型 |
| 边缘大脑 | RDK S100P | xgoduck 的语音调度与设备路由；Vbot 的板载感知、建图与推流 |
| 本体控制 | RDK X5 | 电子皮肤取帧、表情渲染、舵机实时环、SPI 屏驱动 |
| 入口 | 鸭子 Arduino UNO Q | 麦克风、喇叭、摄像头、舵机（FastAPI 9527 / 媒体 9528） |
| 执行体 | 松灵 Piper 机械臂 | 六轴 + 夹爪，CAN can0 |
| 执行体 | 维他动力 Vbot 四足 | 双目 1080p（基线 70 mm）、16 线激光雷达、14 关节（峰值 24.5 N·m） |

## 三个子项目

| 目录 | 本体 | 一句话 | 关键指标 |
| --- | --- | --- | --- |
| [xiaoxie/](xiaoxie/) | RDK X5 | 电子皮肤触觉 + 小屏表情 + 语音对话，摸它开心、拍它生气 | 跨人识别 93/95 = 97.9%；单次判定 74 ms；皮肤 66~70 帧/秒 |
| [xgoduck/](xgoduck/) | 鸭子 + S100P | 一句话调度机械臂、X5、机器狗三台设备 | 跟随 3.93 m → 0.44 m；口令路由零串台；全局急停覆盖三路 |
| [vbot-robot-dog/](vbot-robot-dog/) | Vbot 四足 + S100P | 自主巡检：双目 3D 重建、WebGL 大屏、三层自主、手势握手 | 5.8 万顶点 / 11.6 万面 / 605 ms；20 万点云 60 fps |

三个项目各自独立可跑，合起来是一台中枢带异构本体的雏形。

## 小蝎：触觉、表情与语音

一块自制的 32×32 电阻压力阵列 + 5 通道电容电子皮肤，USB 接入 X5。一次接触切一个事件，从事件的稠密帧里算重心轨迹，取八个量：事件时长、净位移、净速度、直线度、散布半径、有效活动时长、证据充分度、路径总长。RBF 核 SVM 分类，33 个支持向量、14 KB 权重，用纯 numpy 手写推理，不依赖 sklearn。

判定是三层的：SVM 主判；几何规则在净位移 ≥8 taxel、直线度 ≥0.80、速度 ≥1.0 且事件跨度 ≥0.20 s 时覆盖为抚摸（拍打的净位移也能到 10 taxel，但跨度只有 0.06~0.18 s）；事件短于 0.25 s 无条件判拍打。现场采集 261 个真实事件，只用本人 166 个训练，队友 95 个完全不参与训练、只做测试，跨人 93/95。

表情在 ILI9341 320×240 上由 Pillow 逐帧合成、SPI1 直推（CS 24 号针 = `spidev1.1`、DC 16、RST 18），橙色亮面球脸、眨眼、呼吸、三档好感度、说话嘴型、腮红与爱心粒子，整屏 6.5 帧/秒。好感度抚摸 +4、拍打 −8、按压 0，掉电保存。

语音链路：唤醒词「小蝎小蝎」由 sherpa-onnx 在 X5 上流式解码（阈值 0.25），唤醒后应答、录音、上行到电脑侧的 ASR 与 deepseek-v4-flash，TTS 回传播放；答完 8 秒内可直接追问。大模型以 function calling 控制舵机（body_sweep / body_center / body_release），人设每 20 秒向身体服务核对一次真实硬件状态，没接上的关节不会出现在可用工具里。

## xgoduck：一句话指挥四台设备

鸭子当嘴和眼睛，RDK S100P 当大脑。语音进来自动按优先级路由：X5 小蝎 → 机器狗 → 全局急停 → 鸭子本体 → 机械臂 → LLM 闲聊，先命中先执行。

| 口令 | 目标 | 通道 |
| --- | --- | --- |
| 小蝎点头 / 小蝎往前走 | RDK X5 | TCP 9101 |
| 小狗站起来 / 趴下 / 叫一声 | S600 机器狗 | POST /api/action |
| 小狗前进 / 后退 / 往左 / 往右（可带几米） | S600 机器狗 | 按当前位姿换算 → POST /api/mission |
| 小狗去 A / 去 B | S600 机器狗 | 命名航点 → POST /api/mission |
| 小狗跟着我 | S600 机器狗 | 每 2 s 读 person 坐标续派 mission |
| 小狗眼前看到什么 | S600 机器狗 | 取图 + 板载检测 + 感知数据回退 |
| 让机械臂所有关节到 90 度 / 打招呼 / 跳舞 / 扇风 | 松灵 Piper | CAN can0，piper_sdk 0.6.2 |
| 停 / 别动 | 鸭子 + 机械臂 + 狗 | 三路同时下发急停 |

跟随实测离人 3.93 m → 0.44 m，约 12 s 到位并保持；任务占用时再下发会明确拒绝；语音端到端 24.97~32.44 s，其中 TTS 播放占 55%~70%。

## Vbot：机器狗自主巡检

双目 SGBM 深度 → 6 cm 体素融合 → 三维平滑 → marching cubes 出真三角网格，带时间衰减（动态点 6 s 后删、静态墙保留 15 min），单次重建 5.8 万顶点 / 11.6 万面 / 605 ms。大屏是手写的 WebGL 1.0 渲染器，不依赖 three.js 和任何 CDN，承载 20 万点云、SGBM 深度图、60 fps 帧循环、12 扇区覆盖环和实时决策流。

自主分三层：L0 反射 18 Hz、L1 前沿探索 A*、L2 语义决策输出 `{why, target}`，带硬障碍闸与充电闸；安全监督器检测到人过近自动 stop。

交互侧，板端 yolo11n-pose 检测人手，GPT 视觉判定输出结构化 JSON 直接驱动机器人动作：

```json
{"person":true,"hand":true,"gesture":"handshake","which":"right","conf":0.88}
```

这个 JSON 被翻译成 SITUP + SHAKEHAND_L 两条官方预设动作，真机返回 SUCCEEDED——伸右手抬左爪、伸左手抬右爪。摸头检测改成五条硬判据联合，连跑 60 s 零误报。巡检路线规划接入 Metis 云端 CIM 求解 QUBO-TSP，实测解出 14.1611 m，比最近邻基线 15.2759 m 省 7.3%。

## 成员分工

| 成员 | 负责 |
| --- | --- |
| 周炳轩 | 电子皮肤识别（事件几何 + 小样本 SVM）、小屏表情系统、好感度闭环、语音全链路、飞特舵机驱动、systemd 部署 |
| 曲景阳 | xgoduck 语音入口与跨设备路由、机械臂动作编排、机器狗状态 / 视觉 / 移动 / 跟随、全局急停 |
| 孙俊杰 | 机器狗自主巡检、双目 3D 重建与 WebGL 大屏、三层自主探索、手势握手、量子云 TSP |

## 复现

三个子项目各自带依赖清单与启动说明：

```bash
git clone https://github.com/12345qqqde/a-home-for-robots.git
cd a-home-for-robots
```

- **xiaoxie**：X5 侧 `pip install -r requirements-x5.txt` → `x5/install.sh` → 三个 systemd 单元（`x5-eyes` / `x5-body` / `x5-tts`）；电脑侧 `pip install -r requirements-pc.txt`。详见 [xiaoxie/README.md](xiaoxie/README.md)
- **xgoduck**：`pip install -r xgoduck/requirements.txt`；模型约 1.3 GB 用 `xgoduck/scripts/download_models.sh` 获取；地址全走环境变量（`DUCK_HOST` / `X5_HOST` / `DOG_HOST` / `XGDUCK_ROOT`），`xgoduck/.env.example` 是模板。详见 [xgoduck/README.md](xgoduck/README.md)
- **vbot-robot-dog**：板端四个 Python 节点（`dog_node.py` / `dog_h265_push.py` / `dog_voice.py` / `dog_mic_stream.py`）纯 python3 直跑，笔记本侧跑重建、大屏与决策。详见 `vbot-robot-dog/机器狗真机接入交接文档.md`

## 注意

仓库是公开的，提交前确认没有 API Key、授权码、个人令牌；大文件走 Release 附件，不进仓库。
