# VBOT 实景巡检环境（真机双目 · 实时数字孪生）

用机器狗**真机数据**（双目 + 激光 + 位姿）实时重建 3D 场景并显示在浏览器里。
不是假环境：左边是狗眼实拍，中间是狗看到的世界（点云），右边是本体状态，右下是小地图。

- 地址：<http://127.0.0.1:8900/>
- 数据源：机器狗 192.168.43.7 的采集器 `:8766`（经笔记本 SSH 隧道 `18766`）
- 模型：双目 SGBM 稠密深度 + 体素融合（6cm 体素），激光点云按位姿融合，实时增量推送到浏览器 WebGL。

## 架构

```
机器狗 (vbot)
  ├─ /api/left.jpg /api/right.jpg   双目 JPEG 480×270
  ├─ /api/state                     位姿(ros2_bridge) + 激光 900 点 + 电量/姿态
  ▼  ssh -N -L 18766:127.0.0.1:8766 dog
笔记本 inspect/server.py :8900
  ├─ SGBM(nd=64,bs=5) → 深度 → 反投影 → 世界系（fwd=z+0.098, left=-X+0.035, up=-Y, 按 yaw 旋转）
  ├─ 6cm 体素去重（上限 26 万点） + 激光按位姿旋转叠加
  ├─ 二进制增量协议推给浏览器（16B 头 + 16B/点）
  └─ /api/left.jpg /api/right.jpg /api/depth.png /api/state
浏览器 inspect/index.html
  └─ WebGL 点云（真彩 + 距离淡化）+ 1m/5m 网格 + 狗体线框 + 轨迹 + 小地图 + 覆盖环
```

## 启动

```powershell
powershell -ExecutionPolicy Bypass -File D:\视觉抓取\inspect\start_inspect.ps1
```

脚本会：检查 `18766` 隧道（断则重建）→ 检查 `8900`（未起则启动 `inspect/server.py`）→ 打印地址与狗状态。

手动启动等价命令：

```powershell
# 1) 隧道（笔记本 → 狗，狗必须在线且 SSH 免密可用）
ssh -N -o ServerAliveInterval=10 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes -L 18766:127.0.0.1:8766 dog

# 2) 服务
$env:DOG="http://127.0.0.1:18766"
C:\Users\sunjunjie\AppData\Local\Programs\Python\Python310\python.exe D:\视觉抓取\inspect\server.py
```

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 大屏页面 |
| GET | `/api/state` | 位姿/姿态/电量/点数/覆盖/延时/错误 |
| GET | `/api/cloud?since=N` | 点云增量（`CLD3` 头：seq u32、count u32、full u8；点：xyz f32×3 + rgb u8×3） |
| GET | `/api/left.jpg` `/api/right.jpg` `/api/depth.png` | 实时图像（取到即缓存） |
| POST | `/api/reset` | 清空点云 |
| GET/POST | `/api/health` `/api/diag` | 健康检查 / 浏览器回传诊断 |

## 关键参数（server.py 顶部）

- `TICK=1.0` 采集节拍；`STEREO_EVERY=3` 每 3 拍做一次稠密重建
- `VOXEL=0.06` 体素；`MAX_PTS=260000`；`STEREO_W=480`；`BASELINE=0.0695`
- 双目内参（480 宽）：`fx=197.05, fy≈197, cx=239.32, cy=134.68`

## 浏览器交互

拖拽旋转、滚轮缩放、双击复位；底部按钮：跟随狗 / 环绕 / 俯视 / 复位视角 / 清空点云 / 全屏。

## 已知限制

- SGBM 深度在纹理弱/反光地面会稀疏；点云主要覆盖 0.5–4m，远处靠激光。
- 位姿来自 `ros2_bridge`（目前无 SLAM 闭环，走久了会漂）。
- 狗电量低（<35%）时建议先充电，避免走到一半趴下。
- 大屏本身不驱动狗：动作走 `dog_voice` 语音层或 RCP 接口。

## GPT 视觉大脑（percept/gpt_eyes.py :8910）

右侧新增「GPT 视觉大脑」卡片：逐帧理解狗的左目画面 → 结构化 JSON → 驱动狗做表情/动作/说话。

- 启动：py -3 -u D:\视觉抓取\percept\gpt_eyes.py（先保证 18769 隧道与 dog_stream 在跑）
- 页面每 1s 拉 GET http://127.0.0.1:8910/api/vision；「看一眼」= POST /api/trigger；「运行中/已暂停」= POST /api/control
- 理解→动作映射：intent lie→趴下、stand→站起、greet→打招呼(表情32)、happy→开心(20)、shy→害羞(22)、high_five→高五(34)、listen→听我说话(21)；gesture wave→打招呼、peace/thumbs_up/smile→开心；say→狗说话
- 安全：运动类 intent 需 confidence≥0.55；同动作 12s 冷却；无人/置信不足不下发
- 联调：POST /api/mock -d '{"intent":"happy","say":"你好"}' 只允许表情/说话（motion 需 allow_motion=true）
- 事件落盘：percept/events.jsonl（每次理解 + 动作结果）