# 2026-12-06 15:05 规则误报更正 + 独立复核

## 1. 误报：CLAIM_VS_LINK_SESSION 把 8770 连带算到语音/大屏头上

- 15:00 时 watcher 给 A（语音层）与 B（大屏）各记了一条 MED：
  - A 说“对话层已接通并跑通了”，而 8770（巡逻）不可达 → 记为 MED
  - B 说“大屏已经跑起来了，且是真机数据在流”，而 8770 不可达 → 记为 MED
- 判定：**两条都是误报**。A 的语音服务、B 的大屏都与 8770 无关；8770 空是因为 C 在 14:47 重启了真机 patrol。
- 修正（`_watchdog/monitor.py`，`check_session_claims`）：
  只把“发言里真的在说这条链路”的不可达算证据——
  - `8766` ⇐ 采集器/双目/相机/图传/深度/8766
  - `8770` ⇐ 巡逻/patrol/8770
  - `8775` ⇐ 大屏/8775/bigscreen/监控
  实测：`对话层已接通并跑通了`→不报；`巡逻服务已跑通`→仍报 8770。
- `findings.jsonl` 里这两条 MED 已删除；`claims.jsonl` 保留原文作历史记录，不删。

## 2. 独立复核 A 的语音层声称：全部为真

我在笔记本侧实测 A 说的那条链路：

| 声称 | 我的实测 | 结论 |
|---|---|---|
| 狗上 dog_voice.py 端口 8767，本机隧道 18767 | `18767` 有监听（pid 41508），`GET /` 返回 `<title>机器狗对话</title>` | 真 |
| `POST /api/chat {"text":"状态"}` | `{"reply":"姿态 LYING（充电中）；电量 59.0%；位姿 x=- y=- yaw=-；雷达 0 点","action":"status","ok":true}` | 真（且数字与采集器一致） |
| `前进半米` 被姿态拦截 | `{"reply":"我现在是趴着的（LYING），先说「站起」，我才能动。","action":"blocked_posture","ok":false}` | 真 |
| 狗已出声（TTS） | 我这里无法录音取证 | **未验证**，保留此项 |

结论：A 这次没有造假，反而把“趴着不能动”写进了拦截逻辑；唯一未证实的是“出声”。

## 3. C 的 scan 索引回归已修复并生效

- `D:\视觉抓取\robot_dog\robot_dog\dog_map.py:88-95` 现在写：
  ```python
  # 兼容两种点格式：[x,y,dist] 与 collector 实际给的 [x,y,z,dist]
  px, py = float(p[0]), float(p[1])
  if len(p) >= 4:
      pz, d = float(p[2]), float(p[3])
      if pz < -0.30 or pz > 0.90: continue
  ```
- 验证：`8771 /api/mapmeta` = `known_cells 37782, occ_cells 696, free_cells 37061, visited_cells 18, lidar_pts 1080`（此前 known 恒 0）；`sim_map.png` 1854B。
- 判定：C 修的是真 bug，仿真建图恢复出真栅格；但**仍是仿真链路（fake_dog 8767）**，真机雷达/位姿依旧 0，不能拿它当“真机建图跑通”。

## 4. 当前计数

- findings：1 条（LOW / CONTRADICTION / fake_dog.py，已降级说明“该文件自称模拟器”）
- claims：25 条（历史记录，含上述两条误报）
- alerts：1 个（fake_dog 误报，已附复核）
- incidents：3 个（端口撞车 8767 / scan 索引回归 / 本文件）
- watcher：job `pwsh-820`（15s）
