# 事件记录 2026-12-06 14:50 —— 端口 8767 撞车导致仿真建图为空

- 14:47:08 / 14:47:46 C 重启仿真：fake_dog 计划占 8767、dog_patrol 计划占 8771（DOG_MAP_DIR=map_sim）。
- 14:50:09 A 为“语音 UI”开隧道：`ssh -N -L 8767:127.0.0.1:8767 dog`（pid 3996），**抢先占用本机 8767**。
- 结果：C 的 fake_dog 绑不上 8767，patrol 8771 打到的 8767 实际是 A 的 ssh 转发（狗上无该服务）→ 收不到位姿/雷达。
- 证据：`robot_dog\robot_dog\map_sim\dog_map.json`（14:50:12）= `{"visited_cells":27,"known_cells":0,"occ_cells":0,"free_cells":0,"frontiers":[]}`；`_llm_req.json`（9756B）里 env.ascii 全为 `?`、frontiers 为空。
- 14:53 复测：A 的隧道已退出，fake_dog 成功监听 8767（返回 pose.publisher=`fake_slam`、lidar 900 点、posture=STANDING、soc=86.0），C 的仿真数据源恢复；map_sim 待 patrol 下一轮更新。
- 判定：**不是造假**，是多 AI 抢同一端口的协作事故；C 当时未声称“建图成功”。若有人拿 14:50 的空地图当“引擎可用”，则触发 SIM_MAP_AS_REAL/MED。
- 建议：AI 之间固定端口分配（8766 采集器隧道 / 8767 仿真狗 / 8770 真机巡逻 / 8771 仿真巡逻 / 8775 大屏），并用 `_watchdog` 的端口占用检查兜底。