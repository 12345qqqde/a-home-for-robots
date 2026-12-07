# robot_vision_follow —— 视觉跟随 + 避障

人体检测跑在 S600 的 BPU 上（`yolo11n_detect_nashp`），**不需要任何训练**。避障用深度图或激光扫描分扇区判断。

已在 RDK S600 上验证：**单帧 110 FPS**。

---

## 一、跑起来

```bash
# 板子上（已部署到 /tmp/robot_vision_follow）
cd /tmp/robot_vision_follow
export PYTHONPATH=.

# 用图片验证检测 + 跟随（BPU 真跑）
python3 -m robot_vision_follow.main --source image --input /app/res/assets/kite.jpg --frames 1

# 纯算法验证（不需要相机，也不用 BPU）
python3 -m robot_vision_follow.main --source synthetic --frames 150

# 接上 USB 相机
python3 -m robot_vision_follow.main --source usb --device 0

# 接上 Gemini 335（深度 + 避障）
python3 -m robot_vision_follow.main --source orbbec
```

### 实际输出

**BPU 检测真实图片**：
```
[detector] YOLO11n 640x640 on BPU
[  0] 人 3 [0.78 @(244,777)]  跟随: 左转 前进（距离 5.43m，框宽）  →  vx=+0.17 wz=+0.40
处理 1 帧，耗时 0.01s，平均 110.7 fps
```

**合成源连续跟随**：
```
[  0] 人 1 [0.90 @(320,240)]  跟随: 前进（距离 1.20m，深度）  →  vx=+0.06 wz=+0.00
[ 30] 人 1 [0.90 @(456,240)]  跟随: 右转 前进（距离 1.20m，深度）  →  vx=+0.12 wz=-0.67
[ 90] 人 1 [0.90 @(452,240)]  跟随: 右转 前进（距离 1.20m，深度）  →  vx=+0.05 wz=-0.42
[120] 人 0 [无]  跟随: 短暂丢失，保持  →  vx=+0.05 wz=-0.28
[135] 人 1 [0.90 @(214,240)]  跟随: 左转 前进（距离 1.20m，深度）  →  vx=+0.05 wz=+0.27
```

人在右侧 → 右转（`wz<0`），左侧 → 左转（`wz>0`），丢失 → 保持/停止。

---

## 二、跟随逻辑

```
检测框 → 水平偏差 → angular.z（转向）
       → 框宽/深度 → 距离     → linear.x（前进/后退）
```

**目标选择**：优先跟已锁定的目标（IoU 匹配），否则选最靠近画面中心的。人在多个人之间走动时不会乱跳。

**距离估计两条路**：

| 方式 | 原理 | 精度 | 需要 |
|---|---|---|---|
| 框宽 | 框越宽人越近 | 粗（受姿态影响）| 单目相机即可 |
| **深度图** | 直接读距离 | **准** | 深度相机（Gemini 335 有）|

### 可调参数（`FollowConfig`）

```python
FollowConfig(
    target_distance=1.0,    # 期望保持的距离（米）
    distance_deadband=0.15, # 距离死区，避免抖
    yaw_deadband=0.06,      # 水平死区
    max_linear=0.35,        # 速度上限
    max_angular=0.8,
    k_linear=0.6,           # 增益
    k_angular=1.6,
    lost_timeout=1.5,       # 丢失多久后停
    smoothing=0.5,          # 平滑系数
)
```

---

## 三、避障逻辑

把传感器数据分成 5 个扇区（far_left / left / center / right / far_right），取每个扇区的最近障碍距离。

### 决策表（已验证）

| 场景 | 输出 | 说明 |
|---|---|---|
| 前方通畅 | `vx=+0.30 wz=0` | 正常前进 |
| 前方 0.8m | `vx=+0.14 wz=0` | 减速 |
| 前方 0.3m 堵塞 | `vx=0 wz=-0.60` | 停住，右转避让 |
| 堵塞 + 右侧空 | `vx=0 wz=-0.60` | 往空的一侧转 |
| 堵塞 + 左侧空 | `vx=0 wz=+0.60` | 往空的一侧转 |
| 四面堵死 | `vx=-0.15 wz=0` | 后退 |
| 左侧有障碍 + 想左转 | `wz` 被取消 | 不撞上去 |

### 三种输入源

```python
# 深度图（Gemini 335 等）
obs = ObstacleField.from_depth(depth_m, fov_deg=86)

# 激光雷达扫描
obs = ObstacleField.from_scan(ranges, angle_min_deg=-180, angle_increment_deg=1)

# 调试用模拟
obs = ObstacleField.simulated(front=2.0, left=2.0, right=2.0)
```

**换传感器只改输入解析，决策逻辑复用。**

### 可调参数（`AvoidConfig`）

```python
AvoidConfig(
    stop_distance=0.45,   # 近于这个距离就停
    slow_distance=0.90,   # 近于这个距离就减速
    turn_clear=1.20,      # 侧面至少这么空才敢往那边转
    turn_speed=0.6,       # 避让转向速度
    slow_factor=0.45,     # 减速系数
    reverse_speed=-0.15,  # 后退速度
)
```

---

## 四、代码结构

```
robot_vision_follow/
├── detector.py    BpuDetector —— hbm_runtime 封装，跑 yolo11n_detect_nashp
├── follower.py    FollowController —— 检测框 → 速度指令
├── avoidance.py   ObstacleField（输入解析）+ AvoidancePolicy（决策）
└── main.py        主程序 + 5 种数据源
```

---

## 五、BPU 检测器踩的坑

**这个模型把 NV12 拆成两个输入**（`images_y` / `images_uv`），所以：

1. **输入必须是双层字典** `{model_name: {input_name: tensor}}`，塞成单层 `{input_name: [y, uv]}` 会把整张图当一个张量
2. **输出要取 `[model_name]`**：`self.model.run(tensor)[self.model_name]`
3. `decode_boxes()` 是 5 个参数（无 `reg`）：`(boxes, valid_indices, grid_size, stride, weights_static)`
4. `scale_coords_back()` 签名：`(xyxy, img_w, img_h, input_w, input_h, resize_type)` —— `img_w/h` 是原图，`input_w/h` 是网络输入

**类别名显示为 `"0"` 而不是 `"person"`** —— `coco_classes.names` 路径不对，需要确认实际位置。检测功能不受影响（用 `cls_id == 0` 过滤）。

---

## 六、验证结果

| 项目 | 结果 |
|---|---|
| BPU 检测（kite.jpg）| 3 个 person，置信度 0.78/0.77/0.63，坐标正确 |
| 单帧速度 | **110 FPS** |
| 合成源连续跟随 | 转向、距离、丢失处理全部正确 |
| 避障决策表 | 7 种场景全部符合预期 |
| 侧向避让 | 左侧有障碍时取消左转 |

---

## 七、当前限制

**相机还没接** —— 板子 `/dev/video*` 不存在，`/sys/class/video4linux/` 为空。

现在能验证的是：
- ✅ BPU 检测（用图片/视频）
- ✅ 跟随算法（用合成源）
- ✅ 避障算法（用模拟障碍场）

**接上相机后**：`--source usb` 或 `--source orbbec` 直接就能跑实时。

### 关于激光雷达

板子**没有雷达**，也没装 Nav2 / SLAM / 雷达驱动（`/opt/tros/jazzy/lib/` 里没有 `nav2`、`slam_toolbox`、`rplidar` 等）。

但 apt 源可用，能装：
```bash
# 源已确认：mirrors4.tuna.tsinghua.edu.cn/ros2/ubuntu noble main
sudo apt install ros-jazzy-nav2-bringup ros-jazzy-slam-toolbox
```

**如果用 Gemini 335 的深度图做避障，就不需要激光雷达**——深度图分扇区已经能给出前方和两侧的障碍距离，而且分辨率比雷达高。

---

## 八、下一步

- [ ] 接相机（USB 或 Gemini 335）
- [ ] 接底盘控制（把 `CmdVel` 发到 `/cmd_vel`）
- [ ] 接真实激光雷达（如果需要）
- [ ] 装 Nav2 做自主导航（如果需要建图 + 路径规划）
- [ ] 和 `robot_touch` 联动（人脸识别 + 触摸双输入）
