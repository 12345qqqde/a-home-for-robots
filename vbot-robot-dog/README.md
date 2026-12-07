# robot_vision

方块抓取与人员识别的视觉栈。核心算法与 ROS 2 解耦：`core/` 是纯 Python，不接硬件就能跑通和回归；`nodes/` 是薄封装，上真机时才装 rclpy。

## 快速验证

```bash
cd robot_vision                     # 进入包根目录（内含 robot_vision/ 包与 tests/）
python3 -m robot_vision.sim.pipeline  # 合成场景跑完整条链路
python3 -m unittest discover -s tests # 56 项单元测试
python3 ../scripts/evaluate.py --seeds 20   # 20 场景回归
```

Windows 上若没有 `python3` 命令，把 `python3` 换成 `py -3` 即可（本机 Python 3.14 + numpy + scipy 已就绪）。

当前基线（合成数据，含反光空洞与深度噪声）：

```
场景数 20，通过 20（100%）
定位误差 mm: 中位数 0.78 / 均值 1.44
朝向误差 ° : 中位数 0.30
深度融合  : 空洞率 1.52% → 0.00%
```

## 目录结构

```
robot_vision/
├── robot_vision_interfaces/      # 自定义消息（ament_cmake）
│   └── msg/                      # Block / BlockArray / AuthResult / MissionState / Face / FaceArray
├── robot_vision/                 # 主包（ament_python）
│   ├── core/                     # 纯算法，无 ROS 依赖
│   │   ├── types.py              # Block / AuthResult / Grasp 等数据结构
│   │   ├── depth_fusion.py       # 双通道深度融合 + 时域滤波
│   │   ├── block_pose.py         # 点云处理、RANSAC、朝向解算
│   │   ├── grasp.py              # 解析抓取与排序
│   │   ├── face_gate.py          # 质量门控、多帧投票、主目标选择
│   │   ├── confidence.py         # 置信度级联决策
│   │   ├── state_machine.py      # 任务状态机与迁移表
│   │   └── transforms.py         # 四元数、坐标变换
│   ├── nodes/                    # ROS 2 节点，只做消息转换
│   ├── sim/                      # 合成数据与离线链路
│   ├── config/params.yaml         # 全部可调参数
│   └── launch/robot_vision.launch.py
├── scripts/                      # 演示与回归
└── tests/                         # unittest，56 项
```

## 数据流

```
D435 ─► depth_enhance ─► block_detector ─► block_pose ─┐
                                                         ├─► mission_manager ─► grasp_planner ─► arm_executor
USB RGB ─► face_detector ─► recognizer ─► liveness ─► auth_gate ─┘        │
                                                                    supervisor ◄──────┘
```

## 节点与话题

| 节点 | 订阅 | 发布 | 职责 |
| --- | --- | --- | --- |
| `camera_driver` | — | `/camera/color`、`/camera/aligned_depth`、`/camera/infra1/2`、`/camera/camera_info` | D435 出流，锁定曝光 |
| `usb_cam_driver` | — | `/face/image_raw` | 彩色相机，人脸专用 |
| `depth_enhance` | 深度 + 学习深度 | `/perception/depth_fused`、`/perception/depth_conf` | 双通道融合、时域滤波 |
| `block_detector` | `/camera/color` | `/perception/blocks` | YOLO，缺模型时颜色回退 |
| `block_pose` | 检测框 + 深度 + 内参 | `/perception/block_poses` | 点云解算位姿与尺寸 |
| `face_detector` | `/face/image_raw` | `/security/faces` | YuNet |
| `face_recognizer` | `/security/faces` | `/security/faces_id` | SFace + sqlite 底库 |
| `liveness_checker` | `/security/faces_id` | `/security/faces_auth` | Silent-Face，失败即拒绝 |
| `auth_gate` | `/security/faces_auth` | `/security/auth` | 三分合一 + 多帧投票 |
| `mission_manager` | 授权 + 检测 + 执行事件 | `/mission/state`、`/mission/target_block` | 状态机 |
| `grasp_planner` | 目标方块 | `/planning/grasp_pose` | 解析抓取与排序 |
| `arm_executor` | 抓取位姿 | `/execution/status` | 执行或 dry-run |
| `supervisor` | 全链路 | `/supervisor/health` | 置信度级联与健康度 |

## 关键设计

**双通道深度融合**。原生深度延迟低但反光处有空洞，学习重建能补但整体有延迟和尺度偏差。两者逐像素按一致性分配：差异小于 2% 采信原生，差异大采信重建，只有重建有效的补洞并降权。合成数据上空洞率 1.52% 降到 0。

**置信度级联**。每个模块输出置信度，`supervisor` 按三档处理：≥0.70 直接执行，0.50–0.70 重拍，0.30–0.50 换视角或换抓取点，连续失败 3 次才中止。系统不会因为单帧抖动整体停摆。

**解析抓取**。方块几何已知，不用通用 6-DoF 网络。RANSAC 拟合顶面（法向朝向相机偏置，避免拟到侧面），最小外接矩形求朝向，尺寸在方块自身坐标系里量。候选抓取按夹爪开度与可见度排序。

**人脸三级 + 失败即拒绝**。检测、识别、活体串联，质量门控前置。模型缺失或推理异常时活体判 false，宁可误拒不误放行。多帧投票 5 帧中 3 帧一致才确认。

**状态机**。迁移写在表里，非法迁移返回 None 并记录原因，`snapshot()` 直接看出卡在哪一步。

## 接入真机

```bash
# Ubuntu 22.04 + ROS 2 Humble
cd robot_vision
colcon build --packages-select robot_vision_interfaces robot_vision
source install/setup.bash

# 没有相机先跑通链路
ros2 launch robot_vision robot_vision.launch.py use_sim:=true dry_run:=true

# 接真机
ros2 launch robot_vision robot_vision.launch.py use_sim:=false dry_run:=false
```

真机前要补的四件事：

1. 模型文件放 `models/`：`block_yolov8n.onnx`、`face_yunet.onnx`、`face_sface.onnx`、`liveness_minifasnet.onnx`
2. 手眼标定，结果写进 `config/params.yaml` 的 `camera_to_base`
3. 人脸底库 `data/face_gallery.sqlite3`，表 `face_features(person_id, feature)`
4. `arm_executor` 里把 `_move_to` / `_close_gripper` / `_lift` 接到 MoveIt2 和夹爪驱动

## 验证边界

- 离线链路与 56 项单元测试已在本机跑通，结果见上。
- 节点层只做了语法检查，没有在 ROS 2 环境下实际启动过（本机无 rclpy）。上真机第一次 `colcon build` 后要逐个节点验证话题连通。
- 合成数据的噪声模型比真实 D435 简单，现场深度质量要以实测为准。

## 后续

- 挂载 BridgeDepth 作为学习深度通道（`/camera/depth_learned`）
- 自采方块数据微调 YOLO
- 强干扰测试：光照突变、金属件反光、半遮挡
- GG-CNN2 回落分支（倾斜与堆叠场景）
