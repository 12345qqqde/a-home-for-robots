# duck-s100 · 鸭子视觉跟随（S100P 实测版）

鸭子当眼睛和腿，S100P 当脑。视频从鸭子拉，识别在 S100P 上做，指令发回 9527。
鸭子板端一行代码都不用改。

2026-12-05 晚上在 DDC 现场跑通了真链路：鸭子 `172.20.10.6`，S100P `172.20.10.8`，
画面 640×480 @ 9.4 fps，BPU 推理 6 ms，主循环 20 Hz，检测到会场里的人 conf 0.56–0.85。

| 文件 | 作用 |
|---|---|
| `vision_follow.py` | 主程序：取流、解码、检测、选目标、跟随、下发 twist |
| `bpu_detector.py` | BPU 后端，板载 `yolo11n_detect` hbm + 官方 NV12/DFL 工具 |
| `bench_resolution.py` | 量各分辨率耗时，判断瓶颈在采集还是在推理 |
| `scan_duck.py` | 扫网段找鸭子的 9527 |
| `probe_media.py` | 探鸭子音视频接口（9527 代理与 9528 直连），只读 |
| `cockpit/` | 上游 `tools/device-test` 音视频服务包（12 个文件），重装或换板时用 |
| `selftest_follow.py` | 纯算法自测 13 项，不需要鸭子也不需要 cv2 |
| `test_offline_sources.py` | 网络层自测 14 项，含驾驶舱 `duckframe` 边界与裸 JPEG |
| `test_detector.py` | 真模型在真实图片上跑检测，存标注图 |
| `test_pipeline.py` | 端到端：假鸭子推真画面 + 真模型 + `--live` 主循环 |
| `run_all.ps1` | Windows 上一键跑四套 |
| `testdata/` | 测试图片与检测标注样本 |

## 实测数据（RDK S100P）

板子：Ubuntu 22.04.5，内核 6.1.158-rt58，6 核 A78AE，22 GB 内存，
Python 3.10.12，cv2 4.11.0，`hbm_runtime` 与出厂 hbm 模型齐全。

| 项目 | 结果 |
|---|---|
| 跟随算法 / 网络层 / 端到端 | 13 项 + 14 项 + 7 项全过 |
| CPU 推理（yolov8n ONNX） | 1080p **219.9 ms** → 5.3 Hz |
| BPU 推理（板载 yolo11n hbm） | 1080p **6.0–6.1 ms**，首帧 36 ms 含初始化 |
| 裸模型 BPU（`hrt_model_exec perf`） | 1.37 ms/帧，722 FPS |
| 真鸭子流 + BPU | 640×480 @ **9.4 fps**，单帧 41 KB，loop **20.0 Hz**，推理 5–6 ms |

CPU 和 BPU 差 36 倍，**板子上必须走 BPU**，这条不用再讨论。

## 驾驶舱音视频方案（真鸭子画面就是从这里来的）

上游仓库 `LuwuDynamics/xgoduck_runtime_arduino` 的 `master` 分支里有一套「手机驾驶舱」，
文档是 `tools/docs_mobile-cockpit.md` 和 `docs_usb-camera.md`，手机开
`http://<鸭子IP>:9527/mobile.html` 用。

它的音视频**不走主固件**，而是一个独立服务：

| 层 | 位置 | 说明 |
|---|---|---|
| 音视频服务 | `tools/device-test/server.py --port 9528` | 纯 stdlib + `v4l2-ctl` + `arecord/aplay` |
| 主固件代理 | `python/media_proxy.py`，9527 上 `/api/media/*` | 转发到 9528，流接口要求 `X-Device-Test: 1` |

关键接口（实测都能用）：

| 接口 | 作用 |
|---|---|
| `POST /api/media/camera/start` | **开相机。默认不启动，不调用就一直是 503** |
| `GET /api/media/camera/stream` | MJPEG，`multipart/x-mixed-replace; boundary=duckframe` |
| `GET /api/media/camera/frame` | 单帧 JPEG |
| `GET /api/media/status` | 相机/音频/TTS 状态 |
| `POST /api/media/camera/stop` | 关相机 |

采集是 `v4l2-ctl` 按 `/dev/v4l/by-id/*-video-index0` 选设备，强制 640×480 MJPG。

**之前以为鸭子没有视觉，其实只是相机没启动。** 现场实测：
`/api/perception/*` 全 404（那是你们自改运行时的接口），但驾驶舱这套是好的，
`/api/media/status` 返回 `available: true, running: false`，
POST 一下 `camera/start`，1 秒后 `ready: true, device: /dev/video2`，画面就出来了。

一条命令跑通（相机已经开着时 `--start-camera` 也幂等）：

```bash
cd ~/duck_s100/vision
python3 vision_follow.py --duck 172.20.10.6 \
        --stream-path /api/media/camera/stream --start-camera --backend bpu
```

要真动就加 `--live --set-policy --max-vx 0.08 --seconds 20`，先确认鸭子周围有 2 米空地。

## 视频源、推理后端

| 视频源 | 参数 | 场景 |
|---|---|---|
| 驾驶舱流 | `--stream-path /api/media/camera/stream` | 现在真鸭子的画面 |
| 自改运行时流 | 默认 `/api/perception/stream` | 你们自己改过的那套固件 |
| 单帧轮询 | `--source poll` | MJPEG 出问题时的兜底 |
| 本机 UVC 相机 | `--dev 0` | 相机不在鸭子上时单独验视觉 |

| 后端 | 参数 | 实测 |
|---|---|---|
| BPU | `--backend bpu` | 6 ms/帧 |
| CPU | `--backend dnn` | 220 ms/帧 |

## 参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `--duck` | `192.168.1.104` | 也可用环境变量 `DUCK_HOST` |
| `--stream-path` | `/api/perception/stream` | 驾驶舱用 `/api/media/camera/stream` |
| `--poll-path` | `/api/perception/frame` | `--source poll` 用 |
| `--stream-header` | 空 | 额外请求头，可重复；`/api/media/` 开头会自动带 `X-Device-Test: 1` |
| `--start-camera` | 关 | 先 POST 开相机（驾驶舱默认不开） |
| `--backend` | `dnn` | 板子上选 `bpu` |
| `--dev` | 无 | 本机相机编号或路径，给了就不连鸭子 |
| `--dev-size` / `--dev-fps` | `1280x720` / 15 | `--dev` 的采集参数 |
| `--hz` | 20 | 主循环频率 |
| `--max-vx` | 0.10 | 前进/后退上限，m/s。第一次跑 0.08 |
| `--max-wz` | 0.45 | 转向上限，rad/s |
| `--h-desired` | 0.45 | 框高占画面比例，约 1.2–1.5 米 |
| `--conf` | 0.35 | 检测置信度阈值 |
| `--source` | stream | `poll` 走单帧轮询 |
| `--search` | 关 | 丢目标 0.6 秒后原地转着找 |
| `--seconds` | 0 | 跑多少秒退出，0 常驻 |
| `--live` | 关 | 不加就是 dry-run |
| `--set-policy` | 关 | 不在 policy 模式时自动切 |

## 三步验收

1. `--probe`：看 status、帧率、分辨率。判据 640×480 以上、≥8 fps、`control_ready=true`
2. dry-run：看框和左右方向。人靠近时 `vx` 应为负（后退），人在右侧 `wz` 应为负（右转）
3. `--live --max-vx 0.08`：人退后它前进，拔网线 0.5 秒内停，Ctrl-C 后不再动

## BPU 这一档是怎么接的

板子出厂自带，不用自己量化：

```
/opt/hobot/model/s100/basic/yolo11n_detect_nashe_640x640_nv12.hbm
/app/pydev_demo/utils/{preprocess,postprocess}_utils.py
```

`bpu_detector.py` 包成和 `DnnYolo` 一样的接口，主循环零改动。
注意 BPU 用 yolo11n、CPU 用鸭子自带的 yolov8n，同帧框差 3 px 内但**别直接比 conf 绝对值**。

## 重装驾驶舱服务

`cockpit/` 里是上游 `tools/device-test` 的原始文件（直接从 master 拉的）。换板或重装时：

```bash
# 在鸭子（不是 S100P）上
mkdir -p ~/duck-device-test ~/.config/systemd/user
# 传 server.py doubao.py index.html 到 ~/duck-device-test/
# 传 duck-device-test.service 到 ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now duck-device-test
```

相机需要在 USB Host 模式下；用 `cockpit/usb-host.sh` 或网页上的 USB Host 开关。

## 已知限制

- 目标只认 COCO 的 person。找球、找杯子要改类号或换模型
- 距离靠框高比例估，不是真测距；人蹲下、地面不平会误判
- 单目没有深度，贴墙跟人会蹭墙
- 驾驶舱相机是 640×480 起，帧率 9–15 fps；要更高分辨率得改 `server.py` 的采集参数
- 相机默认不启动，忘了 `--start-camera` 就只会看到 503

## 手势识别（可选）

`gesture_demo.py` 用板载 `yolo11n_pose` 读人体关键点，规则判手势，映射成动作：

| 手势 | 动作 |
|---|---|
| 举手 / 双手举 / 双臂张开 | 停 |
| 挥手（1.2 秒内左右摆 2 次以上） | 向前一小步（`--max-vx`） |
| 指向（一只手横伸出去） | 朝那侧转 |

```bash
cd ~/duck_s100/vision
python3 gesture_demo.py --duck 172.20.10.6 --start-camera                  # 只看
python3 gesture_demo.py --duck 172.20.10.6 --start-camera --live --set-policy --max-vx 0.05
```

条件：人站 **1.5–2 米**，上半身和手都要在画面里。真人贴太近、只露头肩时判不出来。
手指手势（比心、剪刀手）需要手部关键点模型，这一版不做。

实测：姿态推理 4–7 ms/帧，画面里 0–5 人波动都跟得上；没做手势时日志是「姿态 N 人 | 手势 无」。

## 故障排查

| 现象 | 先查什么 |
|---|---|
| 503 `Start the camera first.` | 没调 `camera/start`，加 `--start-camera` |
| `/api/perception/*` 404 | 鸭子跑的是官方 0.3.9，不是自改运行时；改走 `/api/media/*` |
| 相机 `available: true` 但 `ready: false` | USB Host 没切、相机没插在带供电的 Hub 上 |
| 循环频率很低 | 没加 `--backend bpu` |
| 鸭子不动但日志正常 | mode 不是 policy、`control_ready=false`、控制权被网页/语音/手柄占 |
| 鸭子一直原地转 | 画面倒置导致左右反，先 dry-run |
| 每 1 秒顿一下 | 指令低于 1 Hz，控制器在超时归零 |
