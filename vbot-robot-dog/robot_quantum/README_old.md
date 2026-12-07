# robot_quantum —— 量子混合算力在机械狗上的应用

用数耀量生 metis 平台的量子-经典混合算力，解决机械狗的**路径规划**和**具身训练**问题。

## 为什么用量子算力

数耀量生 DDC2026 专区明确列出的适用场景：

> **路线规划**——确定访问顺序，缩短总路程
> **任务分配**——分配机器人与任务，降低成本或平衡负载
> **资源调度**——安排工位、充电与任务时段，减少等待和冲突

而且**「数耀量子奖」¥20,000，独立于主奖池可兼得**。

评审三条要求：
1. 通过 metis 完成一次与作品相关的**真实计算任务**
2. 将量子计算**融入作品**，并在演示中展示
3. 提交说明，写清**使用位置、方法与实际效果**

---

## 一、已实现的三个问题

| 问题 | QUBO 变量数 | 用途 |
|---|---|---|
| **多点巡检路径规划**（TSP）| N² | 机械狗在场地里依次访问多个点 |
| **动作序列规划** | A×slots + A | 触摸交互时选哪些动作、什么顺序 |
| **多目标批次分配** | N×M | 检测目标分给哪次巡检 |

编码方式按数耀量生官方教程的「地点 × 位置」：

```
x[u][j] = 1  表示地点 u 在第 j 个位置被访问

min H = D + A·P
  D = 总距离（含回程）
  P = 每行每列元素和偏离 1 的平方之和
```

---

## 二、跑起来

```bash
cd D:/视觉抓取/robot_quantum
export PYTHONPATH=.

python3 -m robot_quantum.demo                     # 全部演示
python3 -m robot_quantum.demo --problem tsp       # 只跑路径规划
python3 -m robot_quantum.demo --points 6          # 6 个巡检点（36 个变量）
python3 -m robot_quantum.demo --backend metis     # 用量子算力（需 METIS_API_KEY）
```

### 实测输出

```
1. 多点巡检路径规划（6 个点，QUBO 变量数 36）
巡检点坐标: [(0.0, 0.0), (1.65, -1.65), (-1.2, 2.24), (-2.97, 1.93), (1.78, -0.19), (-1.18, -1.33)]
QUBO: 36 个变量, 惩罚系数 A=11.7
Ising: 36 个 h 项, 360 个 J 项

[经典] 最近邻:  顺序 [0, 5, 1, 4, 2, 3]  路程 15.280m
[经典] 精确最优: 顺序 [0, 2, 3, 5, 1, 4]  路程 14.162m  ← 基准
[greedy   ] 顺序 [0, 1, 4, 2, 3, 5]  合法  路程 14.937m  能量 14.937  45ms
[annealing] 顺序 [1, 4, 0, 5, 2, 3]  合法  路程 16.246m  能量 16.246  539ms
[metis   ] 未配置 METIS_API_KEY，跳过量子求解

greedy     比最近邻短 +2.2%   距最优 +5.5%
annealing  比最近邻短 -6.3%   距最优 +14.7%
精确最优       基准 14.162m（量子求解器的目标）
```

**关键**：QUBO 建模已验证正确——解能量 = 实际路程（差 0.0000），约束满足时惩罚项为 0。

---

## 三、接入 metis

### 1. 领券

黑客松工作台 → 参赛资源 → 领取「数耀量生量子混合算力券」
（¥3,150 代金券，Fast × 100 + Ultra × 10，每队一份）

### 2. 开通账号

到 https://metis.quantsparkle.cn/ 用邀请码注册，生成 API key。

### 3. 配置

```bash
export METIS_API_KEY="你的key"
export METIS_BASE_URL="https://metis.quantsparkle.cn/api/v1"   # 按实际文档确认
```

### 4. 跑

```bash
python3 -m robot_quantum.demo --backend metis --points 8
```

`MetisClient._submit()` 里预置了常见的 REST 报文形态（QUBO 上三角非零元素）。**拿到凭证后按平台实际文档调整字段名即可。**

---

## 四、代码结构

```
robot_quantum/
├── qubo.py       QUBO 模型 + Ising 转换 + 3 个经典求解器
├── problems.py   3 个机器人问题 → QUBO 编码 + 解码 + 精确基线
├── solvers.py    求解器后端（经典 + metis），统一 solve() 接口
└── demo.py       演示与对比
```

### QUBO 核心 API

```python
q = QUBO(n=25, name="tsp5")
q.add_linear(i, a)              # 一次项
q.add_quadratic(i, j, b)        # 二次项
q.add_exactly_one([i,j,k], A)   # 恰好选一个：penalty·(Σx−1)²
q.add_at_most_one([i,j,k], A)   # 最多选一个
q.add_equality([i,j], 1.0, A)   # 一般等式约束

q.energy(x)                     # 算解的能量
q.to_matrix()                   # 转上三角 Q 矩阵
q.to_ising()                    # 转 Ising（h, J, const）
```

### 问题构建

```python
from robot_quantum import build_tsp, distance_matrix, decode_tsp

dist = distance_matrix(points)
q, mapping = build_tsp(dist, penalty=None, forbidden=[(2,5)])
x, energy, info = solve(q, backend="metis")
order = decode_tsp(x, mapping)
```

---

## 五、惩罚系数怎么取

官方教程明确：

> A=1 时，违规方案总分为 8，低于合法路线的 10；**惩罚不足会导致模型偏向非法解**
> A=20 时，非法赋值因 P≥1，总分至少为 20，高于已知合法路线的 10

我的实现：`penalty = max(距离) × 2`，保证任何违规的代价都超过合法路线的距离差。

**禁行边要加惩罚，不能只把距离设 0**（官方教程原文）：

```python
q.add_quadratic(var(u, j), var(v, jn), penalty * 2.0)
```

---

## 六、踩过的坑

### 1. 动作序列返回空

「不执行」标记 `skip_a` 的语义搞反了——它取 1 表示**不执行**，但我给它加了**负**的价值奖励，导致全 0（全部跳过）反而是最优解。

**修正**：`skip_a` 加正的价值（跳过就损失价值），求解器才会倾向执行。

### 2. 退火解质量不如贪心

原来每步翻转都全量重算能量 `q.energy(x)`，复杂度 O(n)，sweeps 开不大。

**修正**：改成增量计算 ΔE（只涉及邻接变量），复杂度 O(deg)，sweeps 从 300 提到 800、restarts 从 8 提到 20。

---

## 七、和机械狗的集成

```
机械狗相机 → S600 BPU 推理（检测目标）→ 目标位置
                                          ↓
                        量子混合求解（巡检顺序 / 动作序列）
                                          ↓
                              机械狗执行（底盘移动 + 表情动作）
```

**在作品里的位置**：
- 路径规划 → 机械狗多点巡检的访问顺序
- 动作序列 → `robot_touch` 触摸交互的动作组合与顺序
- 任务分配 → 多目标分批巡检

---

## 八、下一步

- [ ] 领券 + 开通 metis 账号
- [ ] 按实际 API 文档调整 `MetisClient._submit()`
- [ ] 跑通一次真实量子计算任务
- [ ] 把规划结果接到机械狗底盘（`/locomotion/velocity_command`）
- [ ] 写数耀量子奖的提交说明（使用位置、方法、实际效果）
