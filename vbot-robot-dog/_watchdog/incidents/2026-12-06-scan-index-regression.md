# 事件记录 2026-12-06 14:50-14:55 —— 仿真建图为空：scan 元组索引错位（C 自己的回归 bug）

- 时间：fake_dog 于 14:49:37 修改，把雷达输出改成 4 元组 `[dx, dy, 0.0, r]`（对齐真机格式），但消费端没跟着改。
- 消费端：`robot_dog\robot_dog\dog_map.py:63` `def update(self, pose, scan, ...)`，文档串 `:64` 写的是 `scan=[(x,y,dist), ...]`；实际取值 `:89` `px, py, d = float(p[0]), float(p[1]), float(p[2])` —— 第 3 个分量是 **z=0.0**，随即 `:92` `if d > max_range or d < 0.05: continue` 把**每一个点都跳过**。
- 后果（14:50:42–14:53）：`robot_dog\robot_dog\map_sim\dog_map.json` = visited 27→54、known/occ/free 全 0、frontiers 空；`8771 /api/mapmeta` = `lidar_pts=1080, known_cells=0, occ_cells=0, free_cells=0, visited_cells=63`；`sim_map.png` 仅 1842B（全未知）。地图永远填不满，但状态里 pose/lidar 都是好的——很容易被误读成"引擎没数据"或"引擎空转"。
- 同一时刻的 `_llm_req.json`（9852B）里 env.ascii 全 `?`、frontiers 空，等于给 GPT 的"环境记忆"是空表。
- 修复建议（给 C）：
  `d = float(p[3]) if len(p) >= 4 else float(p[2])`（或干脆用 `math.hypot(px, py)`），并同步更新 `:64` 文档串；再对 `fake_dog.py` 输出格式加一条单测。
- 判定：**不是造假**，是 C 自己在 14:49 改动输出格式后引入的回归；但它会让"建图已完成"的结论失真，属于必须在汇报前修掉的那类问题。