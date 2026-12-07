# RDK Studio 接入记录

时间：2026-12-05 19:57
设备：RDK S600 机器人 `10.20.40.36`（主机名 `drobot`）

---

## 一、结论

**RDK Studio 已成功连上机器人**，设备 ID `rdk-s600`，6 项探测全部通过。

你打开 RDK Studio 应该能在设备列表里看到它。

---

## 二、怎么接的

RDK Studio 是 Electron GUI，我不能点界面。但它内置了 **moss CLI**，可以直接管理设备注册表。

### 步骤

**1. 解包 app.asar 拿到 moss CLI**

```bash
cd /tmp
npx --yes @electron/asar extract "/d/Ai互动模块/RDK Studio/resources/app.asar" rdkstudio_full
# 494MB，拿到 node_modules/moss/bin/moss.cjs
```

**2. 注册设备**

```bash
cd /tmp/rdkstudio_full
node node_modules/moss/bin/moss.cjs device add rdk-s600 10.20.40.36 \
  --port 22 --user sunrise --kind rdk --key ~/.ssh/id_ed25519_rdk
```

**3. 复制到 GUI 读取位置**

CLI 把设备写在 **工作区级** 的 `.moss/devices.json`，而 GUI 读 AppData。两处都写了：

```
%APPDATA%\rdk-studio\data\devices.json          ← GUI 读这个
%APPDATA%\rdk-studio\data\.moss\devices.json    ← CLI 读这个
```

备份：`devices.json.bak`

---

## 三、moss CLI 完整用法

```bash
moss device add <id> <host> [--port N] [--user U] [--kind rdk|linux]
              [--password-env VAR] [--key PATH]
moss device list
moss device remove <id>
moss device test [id]
moss device fleet <probe> --devices id1,id2 [--concurrency N]
```

**fleet 探测项**：`info` | `processes` | `resources` | `temperature` | `robotics` | `network` | `cameras` | `file_read <path>` | `file_list <path>`

**安全设计**：凭据只存环境变量引用（如 `--password-env MOSS_DEVICE_PASSWORD`），值不写进 `devices.json`。我用的是密钥方式。

---

## 四、探测结果（6/6 通过）

### info

```
hostname: drobot
os: RDK OS | kernel: 6.1.158-rt58-DR-5.1.1-2610202058-gd4b9f0-gf0aa3f | arch: aarch64
board: D-Robotics RDK S600 MCB V1p0
cpu: 18 cores | Cortex-A78AE
memory: 23.6 GiB total / 20.9 GiB available
uptime 1h 26m | load 7.85 7.39 7.44
```

### temperature（19 个 thermal zone）

全部 43–45.5°C，4 个 BPU 簇：
```
bpu0: 44.2 / 44.6°C
bpu1: 44.5 / 43.8°C
bpu2: 45.5 / 44.0°C
bpu3: 44.6 / 44.0°C
```

### resources

```
/          44.5 GiB total, 32.4 GiB avail, 24% used (/dev/sda17)
/boot      108.4 MiB total, 56.1 MiB avail, 46% used
/userdata  1.9 GiB
/ota       7.8 GiB
/log       3.9 GiB
/dev/shm   11.8 GiB
load: 8.42 7.52 7.48
```

load 偏高但无异常进程——是 4 个 `hrut_remoteproc_log` BPU 日志守护进程在跑。

### network

```
eth1  (DOWN)  192.168.127.10/24      ← 网线未插
wlan0 (UP)    10.20.40.36/24         ← WiFi 已连
eth0/2/3 (DOWN)
default via 10.20.40.1 dev wlan0
```

### robotics

```
/opt/tros        (distro: tros)
/opt/ros/jazzy   (distro: jazzy)
ros2: /opt/ros/jazzy/bin/ros2
```

### cameras ⚠️

```
none detected under /sys/class/video4linux
If the hardware should have cameras, check the driver/bring-up before any perception work.
```

**板子没有相机**——这是视觉开发的最大阻塞点。

---

## 五、设备配置内容

```json
{
  "devices": [
    {
      "deviceId": "rdk-s600",
      "kind": "rdk",
      "host": "10.20.40.36",
      "port": 22,
      "user": "sunrise",
      "auth": {
        "method": "private-key",
        "privateKeyPath": "C:/Users/sunjunjie/.ssh/id_ed25519_rdk"
      }
    }
  ]
}
```

---

## 六、你现在可以做的

打开 RDK Studio，设备列表里应该能看到 `rdk-s600`。可用能力：

| 能力 | 说明 |
|---|---|
| 工作台 / 终端 | SSH 终端 |
| 文件 / 代码编辑器 | 远程开发 |
| 远程桌面 | VNC |
| Moss 对话 | 内置 AI Agent（之前你问过「哪个是开发板」）|
| 烧录 | 需 SD 卡读卡器 |
| 板端 Agent（OpenClaw）| 需单独部署 |
| 扩展中心 → 技能 | 从 NodeHub 案例生成 SKILL.md |

也可以继续用我这边：

```bash
ssh rdk                                          # 免密 SSH
cd %APPDATA%\rdk-studio\data
node <moss.cjs> device fleet info --devices rdk-s600
```

---

## 七、下一步建议

**接相机**是当前最关键的阻塞。三个方向：

1. **MIPI 相机** —— 板载 `mipi_cam` 插件在，但要确认硬件型号和排线
2. **USB 相机** —— `hobot_usb_cam` 插件在，即插即用可能性大
3. **把 Orbbec Gemini 335 接到板子上** —— 需要 arm64 版 `pyorbbecsdk2` 或交叉编译 Orbbec ROS 2 wrapper

接上之后就可以：
- 把 `robot_vision` 的 `use_sim` 切成 `false`
- 把我写的 `realcam` 模块移植上去（现在只在 Windows 测过）
- 用 `hobot_dnn` 跑 `.hbm` 模型吃满 4 核 BPU（477 FPS 那个实测）
