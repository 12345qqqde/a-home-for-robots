# VLA 训练可行性评估

评估时间：2026-12-05 20:05
目标：在 RDK S600 上做 VLA（Vision-Language-Action）训练

---

## 一、先说最重要的结论

**S600 板子不能做 VLA 训练，只能做 VLA 推理。**

地瓜官方文档明确写着：

> VLA SDK **不是训练工具包，专为部署设计**
> —— [VLA 模型部署流程概览](https://developer.d-robotics.cc/oe_llm_doc/guide/vla/vla_deployment/overview)

训练必须在**有 NVIDIA GPU 的 PC** 上跑，板子的 560 TOPS BPU 只负责加载量化后的 HBM 模型做端侧推理。

### 官方给的训练环境

| 用途 | conda 环境 | 硬件要求 |
|---|---|---|
| **训练** | `lerobot` | **RTX 5090 + CUDA 13.3** + Python 3.12 + torch 2.11 + lerobot 0.6.2 |
| **量化编译** | `oe_llm_s600` | x86 PC（Docker 镜像）|
| **板端推理** | — | RDK S600 |

---

## 二、完整链路（官方 Pi0 案例）

```
① 训练（PC，RTX 5090）
   pi0_base（HuggingFace 预训练）
        │ finetune（v3.0 数据集，30fps）
        ▼
   checkpoints/030000/pretrained_model（bf16，chunk=50，绝对动作）

② 量化 + 编译（PC，oe_llm_s600/pi0_conver/）
   浮点参考 → 校准 → 伪量化评估 → 编译
        ▼
   3× HBM（w8 nash-p）

③ 板端部署（S600）
   3× HBM + norm_stats_runtime.json + tokenizer/
   服务端 vla_sdk_demo + 客户端 case_client
```

### 模型结构

Pi0 = **PaliGemma(gemma_2b)** + **Gemma 动作专家(gemma_300m)**
- 3 路相机 + 14 维 state/action（pad 到 32）
- chunk=50，10 步去噪
- 量化：int8 权重（w8），动作专家 W8A16

---

## 三、S600 板端实际能力

### 预置支持的 VLA 模型

| 模型 | 说明 |
|---|---|
| **Pi0 / Pi0.5** | Physical Intelligence，官方主推 |
| **SmolVLA** | 轻量版 |
| **Spirit** | 地瓜自研架构 |

> 当前版本 VLA 能力**仅 S600 支持**，S100/S100P 包暂不支持。

### Pi0 板端实测性能（官方 Benchmark）

| 阶段 | 耗时 |
|---|---|
| pre-process | 1.5 ms |
| vision | 18.5 ms |
| language | 39 ms |
| action | 38.5 ms |
| post-process | 0.05 ms |
| **总计** | **98 ms** |
| 内存 | 4.4 GB |

**约 10 Hz 的端到端推理速度**，对机器人操作够用（人类操作频率约 5-10 Hz）。

### 板端资源现状

```
/          45G 总，32G 可用（26% 已用）
/userdata  2.0G 总，1.8G 可用
/ota       7.8G 总，7.4G 可用
内存       23 GiB，20 GiB 可用，Swap 0
BPU        4 簇（bpu_core0-3）
```

**问题**：
- ❌ **没有 PyTorch**（`ModuleNotFoundError: No module named 'torch'`）
- ❌ 磁盘只有 32G 可用——Pi0 的 3 个 HBM 模型 + tokenizer + 预训练权重就占十几 GB
- ❌ BPU 是**推理专用**架构，不支持反向传播，无法训练

---

## 四、训练需要什么

### 硬件

| 组件 | 要求 | 备注 |
|---|---|---|
| GPU | **RTX 5090**（官方配置）| 你的笔记本是 RTX 4060 Laptop，显存 8GB |
| CUDA | 13.3 | 文档提到 CUDA 13.0+ 需装 nightly torch |
| 内存 | 未明确，建议 ≥32GB | Pi0 是 3B+0.3B 参数，bf16 训练 |

### 软件

```bash
conda create -n lerobot python=3.12
conda activate lerobot
git clone https://github.com/huggingface/lerobot.git
cd lerobot
pip install -e ".[core_scripts]"   # 采集/回放/标定
pip install -e ".[training]"       # 训练
pip install -e ".[all]"            # 全部
```

### 模型依赖（两份 HuggingFace 资源）

| 资源 | 说明 |
|---|---|
| `lerobot/pi0_base` | 预训练权重，`lerobot-train` 会自动拉 |
| `google/paligemma-3b-pt-224` | **gated 模型**，需登录 HF 同意 Gemma 许可才能下载 |

网络差时用 `HF_HUB_OFFLINE=1` + 本地下载：
```bash
hf download lerobot/pi0_base --local-dir ./pi0_base
hf download google/paligemma-3b-pt-224 --local-dir ./paligemma-3b-pt-224
# 下载后要改 pi0_base/policy_preprocessor.json 里的 tokenizer_name
```

### 训练命令

```bash
cd lerobot && conda activate lerobot
HF_HUB_OFFLINE=1 lerobot-train \
    --dataset.repo_id=xxx \
    --dataset.root=xxx \
    --policy.type=pi0 \
    --output_dir=./outputs/pi0_training \
    --job_name=pi0_training \
    --policy.pretrained_path=./pi0_base \
    --policy.compile_model=true \
    --policy.gradient_checkpointing=true \
    --policy.dtype=bfloat16
```

### 数据集

- 格式必须 **v3.0**（`CODEBASE_VERSION=v3.0`）
- v2.1 要先转换：`python lerobot/src/lerobot/scripts/convert_dataset_v21_to_v30.py`
- **官方示例数据不开放**，必须自己采集

---

## 五、硬件清单（官方 Pi0 案例参考）

| 设备 | 数量 |
|---|---|
| RDK S600 开发套件 | 1 |
| 松灵 Piper 机械臂 | 2（双臂）|
| RealSense D435i | 3（2 手部 + 1 头部）|
| 机械臂支架 | 1 |
| 3D 打印件 | 手部相机支架 ×2、头部相机支架 ×1 |

> 换其他机械臂/结构也可以，但**必须重新采集数据、重新训练、重新量化编译**。

---

## 六、你的笔记本能不能训

你的设备：**双 GPU 笔记本（Intel UHD 集显 + NVIDIA RTX 4060 Laptop）**

| 项目 | 要求 | 你的 | 结论 |
|---|---|---|---|
| GPU | RTX 5090 | RTX 4060 Laptop | ❌ 差两代 |
| 显存 | 5090 是 32GB | 4060 Laptop 是 8GB | ❌ 差 4 倍 |
| CUDA | 13.3 | 可装 | ✅ |

**8GB 显存训 Pi0（3B+0.3B 参数，bf16）几乎不可能**——即使开 `gradient_checkpointing`，激活值 + 优化器状态也会爆显存。

### 可行的替代路线

**路线 A：云端 GPU 训练**
- 租 A100/H100/5090 按小时计费
- 训练完把 ckpt 拉回本地量化编译
- 板子只做推理

**路线 B：先用小模型验证链路**
- **SmolVLA** 参数量小得多，8GB 显存可能跑得动
- 或者 **ACT**（Action Chunking Transformer）—— Model Zoo 里有 `samples/vla/act`，支持 S100/S600
- 先把「采集 → 训练 → 量化 → 板端推理」全链路走通，再换大模型

**路线 C：只做板端推理**
- 用官方预置的 Pi0/Pi0.5 HBM 模型
- 配合 RoboTwin 仿真做闭环验证
- 不训练，先把部署链路跑通

---

## 七、我能帮你做什么

### 现在立刻能做

**1. 板端部署链路验证**

板子有 4.4GB 内存余量跑 Pi0 推理，磁盘 32G 够放 HBM 模型。官方工具包：

```bash
wget https://archive.d-robotics.cc/downloads/rdk_demo/rdk_s600_demo/pi0_s600.tar.gz
```

我可以下载、部署、跑通 `vla_sdk_demo`，测出实际推理耗时。

**2. 仿真闭环（不需要机械臂）**

官方流程是 PC 跑 RoboTwin 仿真 + 板端推理，通过 TCP 通信：

```
【S600】          【PC】
运行模型    ←→   运行仿真
  等待状态  ←    发送状态
  模型推理
  发送动作  →    接收动作
```

你的电脑装 RoboTwin（需要 Conda + Linux 环境，Windows 要用 WSL2 或 Docker），板子跑推理服务，**不用买机械臂就能验证 VLA 效果**。

**3. 查清量化编译工具链**

```bash
# OE 工具包（S100/S600 通用）
wget https://d-robotics-aitoolchain.oss-cn-beijing.aliyuncs.com/oe/3.7.0/oe-package-3.7.0-s100-s600.tgz

# Docker 镜像（含 CPU/GPU 版）
docker pull registry.d-robotics.cc/deliver/ai_toolchain_ubuntu_22_s100_s600_cpu:v3.7.0
```

**4. 评估训练可行性**

帮你算显存需求、搭训练环境、准备数据集格式转换。

### 需要你先决定的

**你要训什么任务？** 这决定：
- 需要几个相机（Pi0 官方用 3 路）
- 机械臂构型（单臂/双臂、几自由度）
- 数据采集量（一般几百到几千条轨迹）
- 是否必须用 Pi0（还是 SmolVLA/ACT 就够）

---

## 八、关键链接

| 资源 | 地址 |
|---|---|
| VLA 部署概览 | `developer.d-robotics.cc/oe_llm_doc/guide/vla/vla_deployment/overview` |
| Pi0 训练+部署全链路 | `developer.d-robotics.cc/case_doc/advanced/pi0_pi05` |
| Pi0 敲木块仿真案例 | `developer.d-robotics.cc/case_doc/advanced/vla` |
| VLA 模型压缩 | `developer.d-robotics.cc/oe_llm_doc/guide/vla/vla_compression/introduction` |
| S600 大模型工具链 | `developer.d-robotics.cc/rdk_s_doc/Advanced_development/toolchain_development/LLM_Toolchain/rdk_s600` |
| OE 工具链手册 | `toolchain.d-robotics.cc` |
| Model Zoo（ACT 等）| `developer.d-robotics.cc/model_zoo_doc/rdk_s_guide` |
| Pi0 工具包 | `archive.d-robotics.cc/downloads/rdk_demo/rdk_s600_demo/pi0_s600.tar.gz` |

---

## 九、结论

| 问题 | 答案 |
|---|---|
| 板子能训 VLA 吗 | ❌ 不能，BPU 是推理专用，官方文档明确说 SDK 不是训练工具包 |
| 板子能跑 VLA 吗 | ✅ 能，Pi0/Pi0.5/SmolVLA/Spirit 都支持，Pi0 实测 98ms（约 10Hz）|
| 训练需要什么 | RTX 5090 + CUDA 13.3 + lerobot 0.6.2 + 自己的数据集（v3.0 格式）|
| 你的笔记本够吗 | ❌ 8GB 显存训不动 Pi0，建议云端 GPU 或换 SmolVLA/ACT |
| 不买机械臂能验证吗 | ✅ 能，PC 跑 RoboTwin 仿真 + 板端推理，TCP 通信 |
| 我现在能做什么 | 部署 Pi0 到板端、搭仿真闭环、测实际推理耗时 |

**建议路径**：先跑通板端 Pi0 推理 + RoboTwin 仿真闭环（不用买硬件），验证整条链路后，再决定是否投入数据采集和训练。
