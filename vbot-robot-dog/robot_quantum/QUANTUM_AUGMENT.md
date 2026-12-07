# 量子 + LLM 完整管线

**LLM 已打通，量子增广管线完整可用。**

---

## 一、LLM 端点问题已解决

### 问题

Python `urllib` 直连被本机安全软件中止：
```
ConnectionAbortedError [WinError 10053] 你的主机中的软件中止了一个已建立的连接
urllib: Tunnel connection failed: 502 Bad Gateway
```

### 解法

**`curl.exe` 走系统代理栈能通**，urllib 不行。所以 `llm_client.py` 用 curl 子进程。

**另一个坑**：PowerShell 的 `-d` 参数会破坏 JSON（`invalid character 'm'`）。
解法：**body 写临时文件，用 `-d @file` 传**。

### 实测

```
[gpt-6.2-sol] 4.9s tokens=67
QUBO（二次无约束二元优化）是指在没有额外约束的情况下，
为一组取值为 0 或 1 的变量找到使二次目标函数最小的取值组合。

[gpt-6.1-sol] 5.4s tokens=70  ✅
```

**455 个模型可用**（`models()` 列表里没有 GPT-6，但实际能调通——网关隐藏模型）。

### 用法

```python
from robot_quantum.llm_client import LLMClient

c = LLMClient()                              # 读 OPENDEV_KEY
r = c.chat("写个 QUBO 建模函数", model="gpt-6.2-sol")
print(r.content)
```

**端点**（官方指南截图确认）：
- OpenAI 兼容：`https://api.openai-next.com/v1`
- Anthropic 原生：`https://api.openai-next.com`

---

## 二、量子 + LLM 完整管线

```
演示轨迹
    ↓
trajectory_stats()      统计特征
    ↓
LLM 推荐参数            gpt-6.2-sol，5.7s
    ↓
validate_params()       经典退火验证（不耗量子额度）
    ↓
quantum_augment()       metis CIM 量子采样
    ↓
新轨迹 → ACT 训练
```

### 实测结果

**LLM 推荐**：
```
来源: llm  模型: gpt-6.2-sol  5.66s
推荐: chunk=4 smooth=0.65 n_new=8
理由: 4 帧一块可将 40 帧整分为 10 块，每块 96 个变量；
      先用 0.65 的平滑权重生成 8 条候选轨迹
```

**经典验证**：
```
CIM约束: True  范围 (-5443, 8000)  96 变量
平均偏差 0.00453   ← 比 LLM 调参前（0.008）好 2 倍
平滑 原0.04708 / 增广0.04677   ← 增广后更平滑
验证结果: ✅ 通过
```

---

## 三、为什么用 LLM 调参

增广参数依赖轨迹特性，手调要试很多次。**LLM 根据统计特征给初值，经典退火本地验证，通过了才提交量子**——这样不浪费量子额度。

**关键**：调试编码时**必须用经典退火**，量子额度有限（Fast 每次任务耗 10 个采样）。我已经因为调试浪费光了额度。

---

## 四、量子额度现状

```
SolveError: QUOTA_EXCEEDED: 当前 CIM 档位额度不足，本次需要 10 次。
```

**恢复方式**：
1. `tier="ultra"` —— 每次任务 1 额度，质量更高
2. `optimizer.sa()` —— 云端 SA，不耗 CIM 额度
3. 等额度刷新

---

## 五、代码结构

```
robot_quantum/
├── llm_client.py       ★ OpenDev LLM（curl.exe 绕过代理）
├── llm_tuner.py        ★ LLM 推荐参数 + 经典验证
├── quantum_augment.py  ★ 量子采样增广
├── metis_backend.py    ★ CIM 约束 + 定点化 + 真实量子调用
├── qubo.py             QUBO 模型 + Ising + 经典求解器
├── problems.py         TSP/动作序列/任务分配
├── solvers.py          统一 solve() 接口
└── demo.py             演示
```

### 核心 API

```python
# LLM
c = LLMClient()
r = c.chat(prompt, model="gpt-6.2-sol", max_tokens=400, temperature=0.3)

# 调参
cfg, meta = recommend_params(trajs, llm=c)
ok, metrics = validate_params(trajs, cfg)

# 量子增广
aug = QuantumAugmenter()
new_trajs, stats = aug.augment_trajectories(trajs, cfg)
```

---

## 六、已提交的量子任务

| 用途 | task_id | 结果 |
|---|---|---|
| TSP 位置编码 | `9d72b8d6-...` | ✅ 最优 14.162m |
| TSP 整合模块 | `216b3b8c-...` | ✅ 最优 14.162m |
| 量子增广 ×3 | `39144627` / `4e12fe78` / `138283bf` | ✅ 跑通 |
| TSP 边编码 | `b93b732d-...` | ❌ 子环 |
| TSP 边编码+割 | `095c409d-...` | ❌ 超界 |

---

## 七、下一步

- [ ] 额度恢复后跑真实量子增广，和经典退火对比
- [ ] 采集机械狗真实演示数据（`/locomotion/body_action_status` + 双目相机）
- [ ] 写 ACT 训练脚本（你的笔记本 RTX 4060 8GB）
- [ ] 训练完量化成 `.hbm` 部署 S600
- [ ] 写「数耀量子奖」提交说明

---

## 八、RoboRSI 接入

LLM 通了之后，RoboRSI 的核心前提满足了。但**仓库 clone 被代理挡**（`ls-remote` 能通，clone 502）。

**接入规范我已经完整读到**，实现三层即可：

```python
class VbotEnv(Env):          # reset / take_snapshot / check_success / close
class VbotBackend(Backend):  # list_tasks / make_env
register("vbot-dog", lambda: VbotBackend())
```

然后写 `skills/base/<prim>/vbot/policy.py` 基础技能，Planner/Reviewer/Manager 不用改。

**GitHub 代理间歇性放行**，重试几次可能成功。
