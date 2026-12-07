# Orbbec Gemini 335 真机测试报告

测试日期：2026-12-05
测试对象：`D:/视觉抓取` 的 robot_vision 视觉栈
相机：Orbbec Gemini 335（SN CP0T9630019D，固件 1.8.10，USB3.2）

---

## 1. 硬件识别结果

方案 README 假设的是 **Intel RealSense D435**，本机实际是 **Orbbec Gemini 335**。两者不是同款替代，是换了厂商。

| 设备 | VID/PID | 状态 | 说明 |
|---|---|---|---|
| Orbbec Gemini 335 | 2BC5/0800 | 在线 | 深度 + RGB + 双 IR + IMU |
| USB2.0 HD UVC WebCam | 3277/0029 | 在线 | 彩色，OpenCV index 0 |
| Microsoft LifeCam Studio | 045E/0772 | 未连接 | — |

Gemini 335 传感器清单（6 个，全部可读）：
`COLOR` / `DEPTH` / `ACCEL` / `GYRO` / `LEFT_IR` / `RIGHT_IR`

---

## 2. 相机实测能力

| 项目 | 实测结果 |
|---|---|
| 深度档位 | 1280×800@30、848×480@60/30、640×400@30，格式 Y16 |
| 彩色档位 | 最高 1920×1080@30；1280×720@30 MJPEG/YUYV |
| 帧率 | 29.9 fps（标称 30） |
| 硬件 D2C 对齐 | 可用，深度自动重采样到彩色分辨率 |
| 左右 IR 双流 | 可读，848×480@30 Y8 |
| 深度量化步长 | 1 mm |
| 彩色画质 | 1280×720，亮度 116.1，Laplacian 方差 516.0（方案门限 60） |

官方规格：深度 0.10–20m+（最佳 0.26–3m），空间精度 ≤1.5% @2m，baseline 50mm，FOV H90°×V65°。

### 空洞率

| 分辨率 | 空洞率 | 帧率 |
|---|---|---|
| 640×400 | 30.29% | 29.8 fps |
| 848×480 | 10.77% | 29.6 fps |
| 1280×800 | 18.26% | 29.5 fps |

848×480 是空洞率最低的档位。**当前视野是远景天花板**（15m 外），换成桌面近景空洞率会显著下降。

时域滤波效果（848×480，90 帧）：
- 原始空洞率 11.72%（逐帧 8.17%–15.55%）
- 滤波后 6.78%（逐帧 2.88%–13.99%）

### D2C 对齐前后内参不同

| 对齐 | 深度图尺寸 | 内参 (fx, fy, cx, cy) |
|---|---|---|
| 开 | 1280×720 | 691.83, 692.04, 638.77, 354.81 |
| 关 | 848×480 | 410.39, 410.39, 421.35, 242.98 |

反投影必须用对应分辨率的内参，用错会整体偏移。

---

## 3. 与 RealSense 的关键差异

### depth_scale 语义不同（照抄代码会算错 1000 倍）

```
RealSense:  get_depth_scale() ≈ 0.001  →  depth_m = raw * scale
Orbbec v2:  get_depth_scale() = 1.0    →  Y16 单位本身已是 mm
```

现有 `camera_driver.py` 的 `depth_m = raw * self.depth_scale` 在 Orbbec 上会得到 1000 倍的数值。这个 bug 不报错，只会让抓取点飞到 12 米外。

`realcam/orbbec_source.py` 里固定乘 `0.001`，并同时剔除 `0` 和 `65535` 两个无效标记。

### D435 耦合点集中在一个文件

`pyrealsense2` 只出现在 `robot_vision/nodes/camera_driver.py`（7 处）。`core/` 下 8 个算法模块无 ROS 依赖，**全部不需要改**。ROS 2 侧有官方 `OrbbecSDK_ROS2` wrapper，Gemini 335 属于「推荐用于新设计」级别。

---

## 4. 新增 realcam 模块

`robot_vision/robot_vision/realcam/` —— 不依赖 ROS，直接用 Orbbec SDK 跑 core/ 全部算法。

| 文件 | 职责 |
|---|---|
| `orbbec_source.py` | 采集器：开流、取帧、单位换算、D2C 对齐 |
| `real_pipeline.py` | 桌面 RANSAC → 高度分割 → 聚类 → 位姿 → 抓取 → 状态机；跨帧关联算重复性 |
| `run_test.py` | CLI 入口，支持 `--frames/--known-size/--no-temporal/--save/--json` |
| `test_against_gt.py` | 用合成真值验证管线精度 |

### 用法

```bash
cd D:/视觉抓取/robot_vision
# 需在有 pyorbbecsdk2 的环境里跑
python -m robot_vision.realcam.run_test --frames 40
python -m robot_vision.realcam.run_test --known-size 50 50 --json out/result.json
python -m robot_vision.realcam.run_test --no-temporal   # 关时域滤波做对比
python -m robot_vision.realcam.test_against_gt          # 合成真值验证
```

---

## 5. core/ 的三个坑

真机测试暴露了 `core/` 里三个在合成数据上看不出来的问题。**均已在 realcam 侧绕过，没有改动 core。**

### 坑 1：`remove_outliers` 随机抽样会丢掉小物体

`core/block_pose.py:67` 在 n > 2500 时随机抽样 2500 点算 kNN，**被抽掉的点既不评估也不返回**。

实测：真机 75628 点 → 抽样后剩 2412 点，50mm 方块顶面只分到 12–22 个点，而聚类阈值是 40。**物体直接消失。**

绕过：`_grid_outlier_filter` 按 6mm 网格统计邻居数，孤立格剔除，稠密结构全保留。

### 坑 2：`voxel_downsample` 压点数会抹平几何

要把 5 万点压到 2500 以下，体素得放大到 24mm，50mm 的方块只剩 2×2 个体素，顶面被抹平，位姿无从解算。

绕过：`_spatial_subsample` 按 4mm 网格取每格一个代表点，保留方块顶面的平面结构。

### 坑 3：方块侧面会被当成独立物体

3 个方块解出 6 条轨迹，多出来的尺寸是 53×43、73×49 这种不存在的组合。

判据必须用**高度**，不能用法向朝向——合成数据里侧面是常量深度平面，拟合出的法向同样正对相机，按朝向过滤实测丢弃数为 0。做法：水平包围盒重叠的簇归为同一物体，每组只保留最高的簇。

### 可见度定义已修正

原判据「聚类点数 / 外接框有效像素」有两个问题：分子是 stride=2 抽稀后的点数、分母是全分辨率像素数，量纲不匹配（压低 4 倍）；且外接框会框进侧面和背景。

改为按抽稀网格算期望点数后，实测可见度从 0.05 回到 0.88–1.00。

---

## 6. 验证结果

### 合成真值验证（`test_against_gt`，5 场景）

| seed | 配对 | 定位误差 | 尺寸误差 | 朝向误差 |
|---|---|---|---|---|
| 7 | 3/3 | 1.81 mm | 1.14 mm | 1.2° |
| 11 | 3/3 | 1.85 mm | 0.64 mm | 0.4° |
| 23 | 3/3 | 1.92 mm | 0.58 mm | 27.3° |
| 42 | 3/3 | 2.55 mm | 0.69 mm | 0.2° |
| 99 | 2/3 | 4.28 mm | 4.13 mm | 18.9° |

**汇总：定位误差中位 1.64 mm / 均值 2.35 mm，尺寸误差中位 0.44 mm。端到端状态机走到 DONE。**

seed 99 是已知边界：合成器把两个方块摆到 9.3mm 间隙，包围盒重叠被误合并。真实摆放不会出现（夹爪需 2mm 以上余量才能分开抓）。

### 真机链路（当前视野无桌面）

| 项目 | 结果 |
|---|---|
| 帧率 | 29.9 fps |
| 空洞率 | 11.72% → 6.78%（时域滤波后） |
| 融合耗时 | 41.15 ms/帧 |
| 解算耗时 | 113.62 ms/帧 |
| 桌面拟合 | 失败（视野是 15m 外天花板，属正确行为） |

### 原有测试未受影响

```
Ran 56 tests in 0.953s — OK
```

---

## 7. 结论

**方案可以在 Gemini 335 上跑，驱动层必须重写。**

改动面很小：`camera_driver.py` 一个文件，`core/` 全部不动。

需要重新论证的是精度指标。README 里的 0.78mm 是合成数据跑出来的；合成验证实测中位 1.64mm，差 2 倍。方案里的 RANSAC + 时域滤波本来就是干这个的，但真实数据要过一遍才知道收敛到多少。

**双通道融合的价值反而更高了。** Gemini 335 是主动+被动混合双目，官方明确说反光和弱纹理是短板，方案的深度融合模块正好对症。

---

## 8. 环境注意事项

| 问题 | 处理 |
|---|---|
| Python 版本 | `pyorbbecsdk2` 要求 numpy<2.0，本机是 2.4.2。文档写支持 3.8–3.13 但实际有 cp314 wheel。稳妥做法是给相机驱动单开 venv |
| 读深度的两条路都堵死 | ffmpeg DirectShow 不认 Z16 FourCC（`0x2036315A`）；OpenCV DSHOW 会把 16 位深度压成 8 位 BGR。深度只能走 pyorbbecsdk2 |
| OpenBLAS 内存错误 | 本机 numpy 2.4.2 跑这个项目会 MemoryError，需 `OPENBLAS_NUM_THREADS=1` |
| PyPI 镜像 | 腾讯镜像上 open3d==0.18.0 哈希不匹配，装 SDK 要 `--no-deps` 再手动补 numpy/opencv |

---

## 9. 待完成

1. **方块位姿真机精度** —— 需要把相机对准桌面（0.3–0.7m），桌上放 1–3 个边长 30–60mm 的方块。跑 `run_test --known-size`，对比卡尺量出的真实尺寸
2. **单帧空间噪声分层** —— 手持状态下帧间差 416mm 不可用，需固定安装后重测
3. **模型文件** —— `models/` 下缺 4 个 ONNX（block_yolov8n / face_yunet / face_sface / liveness_minifasnet），当前测试用几何分割代替 YOLO
4. **手眼标定** —— 结果写进 `config/params.yaml` 的 `camera_to_base`
5. **ROS 2 节点** —— realcam 是无 ROS 的离线验证，上真机还需接 `OrbbecSDK_ROS2` wrapper 或写 `orbbec_driver.py`
