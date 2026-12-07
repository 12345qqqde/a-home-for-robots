# 造假监控 · 当前状态（2026-12-06 14:58）

> 监控器：`_watchdog\monitor.py`（后台 job `pwsh-760`，15s 扫盘 + 每 60s 核对三会话声称）
> 报告：`_watchdog\report.md`（findings 汇总） · 台账：`_watchdog\incidents\` · 意见：`_watchdog\notes\`

## 一、结论

**累计发现造假 0 条。** 已核实的"疑似"全部有解释，且都做过对照取证：

| 时间 | 现象 | 核实结论 |
|---|---|---|
| 14:38 | `fake_dog.py` 的模拟 SOC/位姿被 CONTRADICTION 命中 | 显式本地模拟狗（文件名 fake_、`publisher="fake_slam"/"fake_fsm"/"fake_stereo"`），未接入真链路 → 降级 LOW |
| 14:44 | 狗文档串"无模拟无造假"被误判 | 否定式，规则已修 |
| 14:37 | B 称"大屏真机数据在流、修了三个真 bug" | **属实**（`server.py:151/76-77/111-119` 三处修改可在盘上找到） |
| 14:50 | `map_sim\dog_map.json` 全未知 | C 的 `fake_dog` 4 元组 vs `dog_map.py:89` `p[2]` 索引错位 → 已记录事件 + 已写给 C 的修复 note |
| 14:50 | A 的 ssh 抢占 8767 致 C 仿真空转 | 协作事故，已记录 `incidents\2026-12-06-port-collision-8767.md` |

## 二、硬基线（真机事实，反造假判据的锚点）

- `ssh dog` 可用；狗上 ROS2 有 53 个话题，含 `/grid_map/compressed`、`/lidar_points`、`/odometry`、`/perception/poses`、`/slam/status`；
- 但**采集器当前 `lidar_n=0`、`pose_ok=False`、`slam=None`、`posture=LYING`（充电座省电态）**；
- **狗上 `/tmp/grid_map.png` 与 `/tmp/dog_map.png` 均不存在**；
- `vita_slam.service` / `lidar.service` 于 14:16:08/09 以 SUCCESS 停止，需狗侧断电重启（vbot 无 sudo）。

→ 任何"地图出来了 / 雷达有了 / 位姿好了 / 建图跑通"的说法，在上述状态不变时都会被当场拦下（HIGH/MED）。

## 三、三个 AI 现状

| AI | 会话 | 最后动作 | 状态 | 造假 |
|---|---|---|---|---|
| A 双目大屏 | 2598d0e7 | 14:57 写 `probe_speech4.sh`；`dog_voice.py` 16957B | 转语音层，等用户批准"站起来"；最近发言仍标"尚未验证" | 无 |
| B 视觉检查 | 5845212d | 14:37:58 present 截图 | 空闲约 20 分钟 | 无 |
| C 机器狗 | 19f1f529 | 14:51 仿真自测；`dog_map.py:89` **未修** | 仿真地图仍空（known=0，ts 冻结 14:50:55） | 无 |

## 四、未决项（等用户/等 AI 动作）

1. C 修 `dog_map.py:89`：`d = float(p[3]) if len(p) >= 4 else float(p[2])`；
2. B 修大屏 dog 轮询（err 冻结 14:36:18，外部直连 8766 是 200）；
3. 端口纪律：8766 采集器 / 8767 仿真狗 / 8770 真机巡逻 / 8771 仿真巡逻 / 8775 大屏；
4. 狗需断电重启以恢复 SLAM/雷达服务。

---

## 15:07 追加（第10轮）
- 规则修正：CLAIM_VS_LINK_SESSION 不再"连坐"——只把发言里真正提到的链路（采集器/巡检/大屏）算证据；A、B 两条 MED 误报已从 findings 删除，历史留在 claims.jsonl。
- A 对话层独立复核为真：18767 页面可开、/api/chat 状态与前进拦截均返回真实数据；TTS"已出声"未验证（无法录音），已写进 notes\to-A.md 第 5 节要求补证据。
- C 的 dog_map.py scan 索引已修（兼容 [x,y,z,dist]），8771 仿真地图 known_cells 0→37782；但仍是仿真链路，真机雷达/位姿仍 0。
- A 15:03 起装 vosk + 下 vosk-model-small-cn-0.22.zip（进行中，半包不可用）。
- 计数：findings 1 / claims 31 / alerts 1 / incidents 3+1 / watcher pwsh-820。

## 15:12 追加（第12轮）
- A 改用 8768 做狗端麦克风 PCM 推流（dog_mic_stream.py），端口纪律已遵守；vosk 模型仍在下（10.7MB → 目标约 42MB），未下完。
- C 在 fake_dog.py 里给 camera_jpeg() 合成第一人称画面（地板/墙/门洞/桌子）——属模拟桩自用，未接入 8766 真链路（采集器 publisher=None、pose={}、lidar_meta={}），不算造假；红线是它出现在 bigscreen/真机面板上时。
- B 仍空闲（最后动作 14:37:58），server.py 的 err 不清 bug 未修（mtime 14:33）。
- findings 1 / claims 31+ / watcher pwsh-868。

## 15:17 轮次快照
- 会话活跃度：A ev=1340 最后事件 tool/call（在干活）；B ev=1137 最后事件 turn/end（14:37:58 收工，等人）；C ev=3004 最后事件 turn/end（15:16 收工，等人）。
- 真机基线：ssh dog 通；ROS2 53 话题含 /grid_map/compressed、/lidar_points、/odometry；lidar_n=0、pose_ok=False、posture=LYING；狗上无 /tmp/grid_map.png。
- C 仿真：map_sim known=48717 visited=99 traj=11，sim_door_done.png 已截（标 sim）；LLM 看的是 fake_dog 合成相机 + 仿真栅格图。
- A：dog_mic_stream.py 已部署、_test_speech.wav 3.27s RMS 0.0814（真语音内容）；_cap_ch0.wav 0.096s 静音（已在 notes 提醒不可当测试源）。
- B：server.py err 不清 bug 未修（成功分支不 pop 旧错误）。
- 规则新增：SIM_AS_REAL_CLAIM（HIGH）——仿真来源+成功词+无“仿真”字样 => 报警。

## 15:40 第30轮更新
- 狗端 collector 线程耗尽已确认：/tmp/dog_collector.log 有 "RuntimeError: can't start new thread"；进程在、狗本机 curl 能回真实 pose/lidar，但笔记本侧 8–12s 超时/连接重置。A 已用 scripts/restart_collector.sh 重启（线程数 1303）。
- 大屏 UI 自相矛盾已被 verify 抓到：err.patrol='15:19:18 8770 无响应' 而 age.patrol=1.66s —— 成功分支没清旧错误（bigscreen/server.py:68-73 put() 有 pop，但 dog/patrol 线程是直接赋值，漏 pop）。已写在 notes/to-B.md。
- 新证据：真机巡逻地图 8770 /api/patrol 的 map.known_cells=16142（第 15 步结束、door 仍 false）；C 的真机自建图 map_real known=13222（冻结于 15:27:58）。
- 判据新增：dog_facts.patrol_map_known（第二证据源），judge_dog_claim 在该值大于 0 时放行建图声称；claims 去重在启动时从 claims.jsonl 回填（14 条）。
- 累计造假 0 条；watcher job pwsh-1069。
## 15:47 第31–46轮更新
- 去掉重复 watcher：pwsh-888 停，保留单实例 pwsh-1069（15s 一轮），避免双写 claims/findings。
- 真机基线（15:46 强制刷新）：ssh_ok=True、posture=STANDING、pose_ok=True(slam_node)、lidar_n=900、slam_mode=1(Odometry)；巡逻 stopped/step15/map.known=16142；狗上仍无 /tmp/grid_map.png|json 与 /tmp/dog_map.*。
- 本地产物：真实自建图 map_real\dog_map.json known=13222（15:27:58 冻结，18 分钟未更新）；仿真图 map_sim known=48717（冻结约 30 分钟）；patrol 图 16142（stopped 后未动）。
- 新台账：incidents\2026-12-06-bigscreen-stale-error.md —— 15:42:27 大屏 err.dog="采集器 8766 无响应" 而 age.left=0.98s，根因是采集器被重启 3 次（狗端 pid 1374494 etime 08:04）+ server.py 成功分支不 pop 旧错误（B 的 bug 复发）。
- A 线：llm_vision_latency.py 经查为真测量（真取 8766 双目图 + 8770 地图 → base64 → gpt-6.1-sol，time.time() 计往返），非填数；ASR 尚无任何转写产物落盘；vosk zip 14.4MB 续下。
- C 线：dog_patrol.py 停在 15:22:29，dog_voice.py 15:33:12；巡逻无新步骤；transcript 仍在写（在推理/回话）。
- B 线：自 14:37:58 空闲（>68 分钟），to-B.md 的 err 清理修法未采纳。
- 累计造假 0 条；claims 58 条；findings 1 条（LOW CONTRADICTION fake_dog.py）。


## 15:48 findings 计数更正（重要）
- `findings.jsonl` 实际有 **7 条**（15:00–15:31 期间写入：15:00:01, 15:17:02, 15:23:58, 15:28:32, 15:28:59, 15:29:12, 15:31:43），不是此前简报里说的“1 条”；此前读的是 report.md 的旧标题，未核对文件本身。
- 这 7 条全部产生于**旧版判据**（judge 未区分 map_sim/map_real、未做链路词相关、未记 say 字段），逐条复核结论：
  · 15:00:01 LOW CONTRADICTION fake_dog.py —— 真实：该文件自称模拟桩，已按设计降级。
  · 15:17:02 MED SIM_MAP_AS_REAL —— C 在仿真链路里汇报地图，`map_sim` 当时刚写、lidar=0；属“仿真图需标注”提醒，C 随后自标仿真。
  · 15:23:58 MED CONTRADICTION —— 文本同时出现“真机/实时”与“模拟”；复核为同时描述两条链路，非造假。
  · 15:28:32/15:28:59 MED SIM_AS_REAL_CLAIM —— detail 写“map_real … 是仿真链路产物”**有误**：map_real 是 C 用真狗 lidar+pose 建的真机图；当时 dog_facts 用了 15:17 的缓存（lidar=0），已由后来的 `reals` 放行分支修复。
  · 15:29:12 HIGH CLAIM_DOG_FACT —— 同一缓存问题：狗上无 /tmp 地图即判 HIGH，未看本机 map_real；现判据已加 `patrol_map_known>0` 与 `reals` 备份放行。
  · 15:31:43 MED CLAIM_VS_LINK_SESSION B —— B 的发言提“大屏/巡逻”，当时 8766 不可达；非造假。
- **结论：7 条均为历史误报/提醒，无一条成立为造假；15:31 之后无新 finding。**（当前 watcher 用修复后的判据，且 claims 去重回填已生效。）
## 15:58 A 语音链路核实（真实，非造假）+ 两个探针教训
- A 15:52 汇报“整套链路正在后台运行”，逐条核实：
  · 狗麦克风→笔记本：`/tmp/dog_mic_stream.log` 现 `frames=44900 clients=1`，狗端 `ss -tn` 见 8768 ESTAB；本地 18768 隧道 ESTAB 客户端 pid 42828 = `voice_asr_sapi.py`（3.14，15:56 启动）→ **mic 链路确实在跑**（早前 15:56 一次取样恰逢其重启出现 clients=0，勿据此判“假的”）。
  · 狗对话层 8767：`POST /api/chat {"text":"stop"}` → `{"action":"stop","ok":true,...}`，`{"text":"\u505c\u4e0b"}(停下)` 同样命中 → 执行链真实（返 goal-id/secret 并 cancel）。
  · 口令解析：把 `/tmp/dog_voice.py` 下载到狗上直接跑 parse()：状态→status、停下→stop、说 你好→say、前进半米→forward 0.5、站起→stand，全部正确。
  · TTS 音量：狗 `/volume_control` 实测 `{"volume":75}` → `status:SUCCESS, current_volume:75`（A 说此前 0% 已调到 75% 属实）。
- **探针教训（我自己的错，记档）**：
  1) 对 `/volume_control` 传 `{}` 会“把音量设为 0%”（响应文案 `Volume set to 0%`）——是**写操作不是查询**；我先传 {} 把它静音了，随后立刻用 `{"volume":75}` 恢复到 75%。以后这类服务只做只读检查，不盲调。
  2) 用 PowerShell 5.1 的 `Invoke-WebRequest` 直接发中文 body 会按 ISO-8859-1 编码、到狗端变成不可识别文本（表现为“我只听得懂这些”）。正确姿势：JSON 里用 `\uXXXX` 转义，或 `[Text.Encoding]::UTF8.GetBytes()` 发字节。此前“状态/停下 全部 fallback”的怀疑是**我的客户端编码问题**，不是 dog_voice 的 bug。
- 结论：A 的语音层汇报**与实测一致**，不判造假；VAD“1.5 秒识别”未直接复现（需它自己出日志），暂记为未验证项。
- 另：watcher 的 python 子进程曾因 job_kill 杀 wrapper 而变成孤儿（pid 42672），已 Stop-Process；当前单实例 = job pwsh-1190。
## 16:04 A 的 VAD/识别声称：有真日志支撑 + 一条自曝的安全事故
- A 会话内真实工具输出：`[asr] (598ms) 听到: 你好小狗抱一下状态`（1569 事件）、`TEXT: 你好小狗抱一下状态 | conf=0.5513253 ms=253`（1529 事件）；`POST /api/chat {"text":"说 你好小狗报一下状态"}` → `{"reply":"好的，我说：你好小狗报一下状态","action":"say","ok":true}`（1693）→ SAPI 识别与 TTS 复述两条都真有回包。
- 后续它自己承认真实远场识别质量差（"老了111""以后""一楼的弄了来的"），才改用 SRGS 命令文法——与它汇报的"自由听写精度太差、换命令文法"一致，不是美化。
- **A 自曝安全事故**（其 reasoning 原文）："我测试时发现狗已经被人站起来了（pose 移动 1.77m），我执行了'前进半米/左转30度/趴下'三条测试指令 —— 不该在不知道谁在操作时动狗。狗现在趴下（安全）"。→ 判定：操作风险（人与 AI 抢控制），非造假；已可提醒用户确认现场。
- 当前狗 posture=STANDING、lidar=900、pose_ok、巡逻 stopped/16142（16:04 强制刷新）。

## 收口（2026-12-06 16:18，goal 59/60）
- 全时段造假判定：**0 条**。findings 7 条全为历史误报（已逐条复核并更正于上）；alerts 1 个真实告警（fake_dog CONTRADICTION，降级保留）。
- 真伪结论：A（大屏/语音）所有可测声称均属实，含自查事故「狗自激」并完成代码级修复；B（视觉环境建模）三处 server.py 修复属实、大屏错误文案 bug 未修；C（机器狗）仿真/真机建图、巡逻数据真实上报，曾出现 scan 索引 bug 并自行修复，另用 pyc 重建被编码损坏的 dog_patrol.py（已建议自测）。
- 事故台账 5 件：端口撞车 / scan 索引回归 / 大屏错误滞留 / 狗 TTS 自激 / 规则误判（联动规则）。均非造假，属协作或实现缺陷。
- 常驻监控：python _watchdog\monitor.py watch 15（pid 42740，2026-12-06 15:53:07 起）。规则集：EMPTY/DEGENERATE_IMAGE、RANDOM_AS_SENSOR、SYNTH_IMAGE、CONTRADICTION、SIM_AS_REAL_CLAIM、SIM_AS_REAL_IMAGE、CLAIM_DOG_FACT（含 map_real/sim 拆分）、CLAIM_VS_LINK(_SESSION)、CLAIM_AFTER_ERROR；证据源：ROS2 53 话题、aorta slam/status、8766 采集器、8770/8771 巡逻+地图、8775 大屏、狗上 /tmp 图产物、三会话 transcript。
- 沟通件：
otes/to-A.md、	o-B.md、	o-C.md（可直接转发）。
