# Metis 量子-经典混合算力 · 使用文档与作品说明

> 团队：**Lucat001小蝎机器人**（账号 `sun_12`）
> 平台：数耀量生 QuantSparkle.ai · 控制台 `https://metis.quantsparkle.cn`
> 用途：**数耀量子奖**参赛 —— 机器狗巡检路径优化 + 具身训练轨迹增广
> 配套可视化：双击打开 [`metis作品展示.html`](metis作品展示.html)（单文件离线展示页，评委可直接看）
> 数据来源：真实云端任务回执（2026-12-05/06），结构化数据见 [`viz_data.json`](viz_data.json)

---

## 一、这个平台是什么

数耀量生主张 **「Quantum for AI」**，用量子计算加速 Physical AI（具身智能）。控制台有四大模块：

| 模块 | 状态 | 说明 |
|---|---|---|
| 数据预处理 | 🔒 联系商务开通 | 具身数据清洗与结构化 |
| 量子模型训练 | 🔒 联系商务开通 | 隐空间玻尔兹曼能量景观训练 |
| 量子采样增广 | 🔒 联系商务开通 | Real2Real 量子增强引擎 |
| **量子-经典混合算力** | ✅ **团队密钥已解锁** | **QUBO/Ising 组合优化求解器（SA + CIM）** |

**关键认知**：我们的 `qsk_` 额度密钥实际解锁的是**混合算力模块**——一个把组合优化问题写成二次型矩阵（QUBO/Ising），交给云端求解的服务，**不是 GPU 模型训练服务**。两条求解通路：

- **SA（模拟退火）**：经典求解器，底层 OpenJij。**不消耗 CIM 量子额度**，适合大量跑经典对照。限速 10 次/分、单线程、300s 超时。
- **CIM（相干伊辛机）**：量子启发求解器，玻尔兹曼采样。分 `fast`（每任务 10 采样）和 `ultra`（每任务 1 采样）两档。限速 1 QPS / 5 QPM。

> 官网宣传的「Real2Real 引擎 / 量子大脑 / 复杂任务 +33%」属于那三个**商务开通**模块的联合试验口径，本密钥默认调不到，且需独立验证——**不要直接采信**。

---

## 二、我们现在用到什么（真实成果）

已在 `robot_quantum/` 中落地两类应用，**11 个云端任务全部成功**（1 个 SA + 10 个 CIM fast）。

### 应用一：机器狗巡检路径量子优化（TSP）

6 个巡检点（含充电桩起点）的遍历顺序 = 旅行商问题。

- **真实坐标**（米）：`(0,0) (1.65,-1.65) (-1.2,2.24) (-2.97,1.93) (1.78,-0.19) (-1.18,-1.33)`
- **编码**：36 变量位置编码 QUBO（`x[u,j]`=第 j 步访问点 u），`scale=85`、`penalty=596`
- **结果**：CIM 量子解 `[1,5,3,2,0,4]`，路程 **14.161 m**，能量 **−4744**
  - 与 6! 全排列精确最优 `[0,2,3,5,1,4]`（同 14.161 m，同一回路）**偏差 +0.00%**
  - 比经典最近邻 `15.276 m` **缩短 7.31%**
  - 任务 ID `216b3b8c-db7d-454d-a28b-63ca4d86d3dc`，耗时 12.9s
- **14 位约束工程**：CIM 要求 QUBO 转 Ising 后**行和也落在 14 位整数** `[-8191,8192]`。惩罚项 `(Σx−1)²` 展开使行和≈`4×penalty`，必须自动搜索 `scale`（坐标分辨率 11.76 mm），实测行和/系数范围 `[0,8186]` ✓ 通过。
- **科学试错**：边编码（30 变量）会产生三个二元子环 `(0↔5,1↔4,2↔3)`；边编码+迭代加割会撑爆 14 位限制 → 最终选**位置编码**（one-hot 约束天然消除子环）。

### 应用二：量子采样为具身训练增广轨迹

真实演示稀缺是 ACT/VLA 训练瓶颈。把动作序列编码为 QUBO，用 CIM 玻尔兹曼采样生成多样且物理一致的新轨迹（无仿真、无 sim2real gap）。

- **管线**（`quantum_augment.py`）：演示轨迹 → `trajectory_stats` → LLM 推荐参数（`gpt-6.2-sol`，5.66s，chunk=4/smooth=0.65/n_new=8）→ **经典 SA 验证**（不耗量子额度）→ **CIM 量子采样**（192 变量，10 采样/任务）→ 新轨迹 → ACT 训练
- **6 个真实 CIM 增广任务**（各 192 变量 = 4 帧×6 维×8bit，10 采样，全 succeeded）：

  | 任务 ID | 最优能量 | 任务 ID | 最优能量 |
  |---|---|---|---|
  | `dde6451f` | −216740 | `39144627` | −123044 |
  | `871dd2c7` | −138344 | `4e12fe78` | −167400 |
  | `6fa4f66a` | −138158 | `138283bf` | −146359 |

- **质量量化**（经典验证）：平均偏差 `0.008 → 0.00453`（**降 43%**），平滑度 `0.04708 → 0.04677`（更平滑）。
- **采样特征**：每任务 10 个采样能量从最优到正值散布（玻尔兹曼分布），取**最低能量样本**解码回动作空间；正能量样本违反约束需过滤。

> ⚠️ **诚实结论**：经典 SA 验证已证明增广轨迹更贴近演示、更平滑。**CIM 相对经典 SA 的额外增益仍需 A/B 实证**——正用剩余 500 次 fast 额度做对照。

---

## 三、我们应该怎么用

### 3.1 三条调用路径

**① 官方 SDK（推荐，`metis-sdk 0.1.2`，需 Python ≥ 3.12）**

```python
from metis_sdk import Optimizer, Qubo, SAParameters
import os

opt = Optimizer(api_key=os.environ["METIS_API_KEY"])   # qsk_...
model = Qubo(matrix)                                    # 对称整数矩阵

res = opt.sa(model, SAParameters(num_reads=20))         # 经典退火，不耗 CIM 额度
res = opt.cim(model, level="fast")                      # CIM 量子，10 采样
best = res.candidates[0]                                # 最低能量样本
q = opt.get_quota(team_slug)                            # 查额度
```

**② 直接 REST API（已实测可用）**

```
POST https://metis.quantsparkle.cn/v0/optimization-tasks
Authorization: Bearer qsk_...
{ "type":"qubo", "matrix":[[...]], "optimizer":"cim", "level":"fast", "sample_number":10 }

GET  /v0/optimization-tasks/{id}        # 查任务
GET  /v0/optimization-tasks?limit=100   # 列表
POST /v0/optimization-tasks/{id}/kill   # 终止
GET  /v0/teams/{slug}/quota             # 额度
GET  /v0/me                             # 团队信息
```

**③ 本地退火** `opt.local_sa(...)`：不耗任何云额度，适合离线调试。

> **踩坑记录**：① 路径前缀是 `/v0/` 不是 `/v1/`；② 鉴权头必须 `Bearer`，用 `ApiKey` 头或错路径会返回误导性 401/403；③ 本机 curl schannel 失败（`SEC_E_NO_CREDENTIALS`），改用 **Python requests（OpenSSL）** 即通；④ 大量请求后服务器会断连，需重试+间隔。

### 3.2 问题约束（编码时必须满足）

- **QUBO**：1–999 变量，矩阵对称，元素整数 `[-8192, 8191]`；转 Ising 后**行和与上三角都要 14 位** `[-8191, 8192]`（最难，惩罚项会放大行和）。
- **Ising**：1–1000 变量，零对角，`J/h` 整数 `[-8191, 8191]`。
- 实用技巧：距离/权重先 `round(值×scale)` 取整，`scale` 自动搜索使行和恰好不溢出（见 `metis_backend.build_tsp_cim`）。

### 3.3 还能编码哪些具身子问题

| 子问题 | 编码思路 | 现状 |
|---|---|---|
| 抓取姿态选择 | 候选抓取离散择优 → QUBO | 可扩展 |
| 抓取顺序排序 | 多物体操作序列 → TSP 类 | 可扩展 |
| 多机任务分配 | 分配矩阵 one-hot | `solve_assignment_quantum` 已实现 |
| 特征/超参选择 | 稀疏选择 → one-hot QUBO | 可扩展 |
| 巡检路径 | 位置编码 TSP | ✅ 已达最优 |
| 训练数据增广 | 动作序列 QUBO + CIM 采样 | ✅ 6 任务 |

### 3.4 额度策略

| 档位 | 已用 | 可用 | 建议用途 |
|---|---|---|---|
| CIM fast | 100 | **500** | 批量增广、量子 vs 经典 A/B 对照 |
| CIM ultra | 0 | **60** | 关键任务求更优解 |
| 云端 SA | — | 不耗 CIM 额度 | 大量经典对照、参数验证 |

> 额度已刷新充足（旧文档「耗尽」已过时）。**最划算的下一步**：用 fast 额度做「量子增广 vs 经典 SA 增广」A/B 对照，量化真实增益——既推进具身训练，又满足量子奖「通过 metis 完成与作品相关的真实计算任务」的要求。

---

## 四、边界（不能做什么）

- ❌ **不训练网络权重**：Metis 混合算力是优化求解器，VLA/ACT/Pi0 的训练仍需 NVIDIA GPU。S600 BPU 只推理；笔记本 RTX 4060 8GB 训不动 Pi0，建议 SmolVLA/ACT 或云 GPU（见 `robot_quantum/VLA_FEASIBILITY.md`）。
- 🔒 **商务模块未开通**：真正的「量子模型训练 / Real2Real 增广引擎」需联系 `hi@quantsparkle.ai`。
- ⚠️ **量子优势未证实**：+33% 是营销口径，需独立 A/B 验证。
- 📏 **规模限制**：当前 TSP 仅 6 点（36 变量），更大规模需分块或降精度以满足 14 位约束。

---

## 五、可视化展示页（给评委看）

**[`metis作品展示.html`](metis作品展示.html)** 是单文件离线交互展示页，**双击即可打开，无需联网、无外部依赖**。所有图表由真实任务数据驱动渲染：

1. **粒子动画首页** —— 团队、竞赛徽章、四项核心指标（11 任务 / 7.31% / 43% / 560 额度）
2. **平台能力** —— 四模块解锁状态、混合算力规格
3. **应用一·巡检路径** —— 可切换「量子解 / 最近邻 / 对比」的路线图、能量对比图、14 位约束工程、编码选型试错
4. **应用二·轨迹增广** —— 六步管线图、6 个真实任务卡片、可切换任务的采样能量分布、解码后的动作轨迹曲线、增广质量量化
5. **怎么用** —— SDK / REST API 代码、可扩展子问题
6. **额度总览** —— 实时额度条、11 任务时间线
7. **边界与展望** —— 诚实边界 + 下一步计划

> 数据核验：展示页 JS 已通过沙箱安全运行时验证（无错误，全部图表元素正确生成）。原始任务数据 [`metis_tasks_full.json`](metis_tasks_full.json)，结构化展示数据 [`viz_data.json`](viz_data.json)。

---

## 六、关键文件索引

| 文件 | 内容 |
|---|---|
| `robot_quantum/robot_quantum/problems.py` | TSP/分配/动作序列 QUBO 构造 + 精确基线 |
| `robot_quantum/robot_quantum/metis_backend.py` | `check_cim_limits`/`build_tsp_cim`/`decode_tsp_cim`/`solve_tsp_quantum`/`solve_assignment_quantum` |
| `robot_quantum/robot_quantum/quantum_augment.py` | `QuantumAugmenter`：`build_chunk_qubo`/`decode_chunk`/`_fit_scale`/`sample`/`augment_trajectories` |
| `robot_quantum/README.md` · `QUANTUM_AUGMENT.md` | 原始实验记录 |
| `viz_data.json` | 展示页用的结构化真实数据 |
| `metis_tasks_full.json` | 11 个云端任务完整回执 |
| `metis作品展示.html` | 评委可视化展示页 |