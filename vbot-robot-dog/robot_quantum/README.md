# robot_quantum —— metis 量子算力驱动的机械狗路径规划

**量子计算已真实跑通，6 点 TSP 达到精确最优解。**

## 核心结果

```
task_id: 216b3b8c-db7d-454d-a28b-63ca4d86d3dc
量子解: [1, 5, 3, 2, 0, 4]  路程 14.162m
规模: 36 变量, scale=85, 惩罚=596, 12.9s

精确最优: [0, 2, 3, 5, 1, 4]  14.162m
最近邻:   [0, 5, 1, 4, 2, 3]  15.280m
量子解距最优:     +0.00%   ← 达到最优
量子解比最近邻:   +7.31%   ← 比经典启发式短 7.3%
```

**直接满足「数耀量子奖」评审要求**：通过 metis 完成了一次与作品相关的真实计算任务。

---

## 一、装 SDK

```bash
# Python ≥ 3.12
python -m pip install "metis-sdk @ https://metis.quantsparkle.cn/sdk/v0.1.2"
export METIS_API_KEY="你的key"
```

API Key 在 https://metis.quantsparkle.cn/console/api-keys 生成。

---

## 二、跑

```python
from robot_quantum.metis_backend import solve_tsp_quantum

points = [(0,0), (1.65,-1.65), (-1.2,2.24), (-2.97,1.93), (1.78,-0.19), (-1.18,-1.33)]
r = solve_tsp_quantum(points, tier="fast")
print(r.order, r.length, r.task_id)
```

---

## 三、CIM 的三条硬约束（踩坑重点）

从 SDK `_validation.py` 源码挖出来的：

```python
# 1. Q 必须对称
if not np.array_equal(matrix, matrix.T):
    raise ValueError("matrix must be symmetric")

# 2. 元素必须是整数，[-8192, 8191]
raise ValueError("Q must contain 14-bit integer weights in [-8192, 8191]")

# 3. QUBO 转 Ising 后还要 14 位 —— 最容易漏！
sums = matrix.sum(axis=1)
edges = np.triu(matrix, k=1)
lo = min(edges.min(), sums.min())
hi = max(edges.max(), sums.max())
# 要求 lo >= -8191 且 hi <= 8192
raise ValueError("QUBO requires 17 bits after conversion to Ising; the limit is 14")
```

### 为什么第 3 条最难

**行和也要在范围内。** 惩罚项 `(Σx−1)²` 展开后：

```
对角项: pen·(1−2) = −pen
二次项: pen（对称填两侧）
n=6 时每行 6 个变量 → 行和 ≈ −pen + 5·pen = 4·pen
```

`pen = 4092` 时行和会远超 8192。

**解法**：`build_tsp_cim()` 自动搜索最大可用 scale：

```
scale=85  惩罚=596  分辨率 11.76mm  行和/上三角 [0, 8186] ✅
```

---

## 四、编码选择：位置编码 vs 边编码

| 编码 | 变量数 | 子环 | 行和压力 |
|---|---|---|---|
| **位置编码** `x[u][j]` | N² | **天然消除** | 较大但可控 |
| 边编码 `x[e]` | N(N−1) | **需额外约束** | 小 |

先试边编码（30 变量，scale 能到 105），但**解出三个子环**：

```
选中的边: [(0,5),(1,4),(2,3),(3,2),(4,1),(5,0)]   ← 0↔5、1↔4、2↔3 三个二元环
```

度约束满足了，但不是哈密顿回路。迭代加割会**撑爆 14 位限制**。

**最终用位置编码**——双射约束让子环不可能出现。

---

## 五、代码结构

```
robot_quantum/
├── metis_backend.py   ★ CIM 约束检查 + 定点化建模 + 真实量子调用
├── qubo.py            QUBO 模型 + Ising 转换 + 3 个经典求解器
├── problems.py        TSP/动作序列/任务分配的编码解码 + 精确基线
├── solvers.py         统一 solve() 接口
└── demo.py            演示与对比
```

### `metis_backend.py` 关键 API

```python
check_cim_limits(Q)        # → (lo, hi, ok)
build_tsp_cim(dist)        # → (Q, scale, penalty, info) 自动搜 scale
decode_tsp_cim(x, n)       # → order
solve_tsp_quantum(points)  # → QuantumResult
solve_assignment_quantum(cost)
```

---

## 六、和机械狗的集成

```
机械狗相机 → S600 BPU 检测目标 → 目标位置
                                    ↓
                    metis CIM 量子求解（巡检顺序）
                                    ↓
                    机械狗执行（/locomotion/velocity_command）
```

量子解的 `order` 直接就是机械狗的访问顺序。

---

## 七、额度

| tier | 消耗 | 说明 |
|---|---|---|
| `fast` | 10 次/任务 | 默认 |
| `ultra` | 1 次/任务 | 高质量模式 |

每队 ¥3,150 代金券（Fast × 100 + Ultra × 10）。**调试用经典后端，确认模型正确后再提交量子。**

---

## 八、已提交的量子任务

| task_id | 问题 | 结果 |
|---|---|---|
| `9d72b8d6-9fbd-4e6f-bef5-1aab0457428e` | 6点TSP 位置编码 | ✅ 最优 14.162m |
| `216b3b8c-db7d-454d-a28b-63ca4d86d3dc` | 6点TSP 整合模块 | ✅ 最优 14.162m |
| `b93b732d-f631-44fa-a269-c9589a608b39` | 6点TSP 边编码 | ❌ 有子环 |
| `095c409d-...` | 6点TSP 边编码+割 | ❌ 系数超界 |

---

## 九、下一步

- [ ] 接到机械狗底盘，实测巡检
- [ ] 试 8-10 点 TSP（变量数 64-100），看量子优势是否更明显
- [ ] 用 `ultra` tier 试一次
- [ ] 写「数耀量子奖」提交说明（使用位置、方法、实际效果）
