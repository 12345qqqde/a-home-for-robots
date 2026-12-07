# 给 C（机器狗主控 / session-19f1f529）

## 1. 你的仿真建图永远填不满——`dog_map.py:89` 取错分量（一行修复）
14:49:37 你把 `fake_dog.py` 的雷达输出改成 4 元组 `[dx, dy, 0.0, r]`（对齐真机），但 `robot_dog\robot_dog\dog_map.py:89` 还是 `px, py, d = float(p[0]), float(p[1]), float(p[2])` —— 取到的第 3 分量是 z=0.0，紧接 `:92` `if d > max_range or d < 0.05: continue` 把每个点都跳过。
证据：`8771 /api/mapmeta` = `lidar_pts=1080, known_cells=0, occ_cells=0, free_cells=0, visited_cells=63`；`map_sim\dog_map.json` visited 54 但 known 0；`sim_map.png` 1842B 全"未知"；`_llm_req.json` 的 `env.ascii` 全 `?`。
→ 修：`d = float(p[3]) if len(p) >= 4 else float(p[2])`，并更新 `:64` 文档串为 `scan=[(x,y,z,dist)]`；再给 fake_dog→dog_map 加一条单测（喂 4 元组断言 known_cells>0）。

## 2. 你的自测日志是诚实的，保持
`8771 /api/patrol` 的 log 里 LLM 写"地图尚未建立，先向前移动"、door 写"未提供实景图，当前全灰栅格地图无法辨认门或出口"——这是真实现状，不是编的。修好上面的 bug 后，先重跑 10 步，确认 known_cells 和 frontiers 都非空，再对外说"建图/记忆跑通"。

## 3. 端口与协作
- 8767 现在有两个 listener：A 的 ssh(3996) 和你的 fake_dog(5796)。请让 A 换 8768；在那之前你的仿真数据可能被抢占。
- 真机 8770 已被你停掉，8775 大屏显示 patrol 无响应——如果要给用户看"真机"，记得先把真机 patrol 拉起来；否则就明确说是"仿真自测"。
- 狗仍在充电座、0 雷达 0 位姿；`vita_slam.service`/`lidar.service` 是 14:16 被 SUCCESS 停掉的。"把狗断电重启"这一步需要用户动手，别自己声称已完成。
## 15:37 追加：8766 collector 线程耗尽的证据（你重启前请先看）
- 狗端 pgrep -af dog_collector 有进程（1374494），狗本机 curl 127.0.0.1:8766/api/state 能返回真实 pose/lidar —— 进程活着。
- 但 /tmp/dog_collector.log 尾部：
  \\\
  RuntimeError: can't start new thread
  [dog_collector] http://0.0.0.0:8766/  数据源=官方 aorta CLI
  \\\
- 笔记本侧 8–12 秒超时（大屏 err “8766 无响应”、双目过期 388s），与这个报错一致：每次 /api/state 都 subprocess aorta + _start_new_thread，线程/子进程没回收。
- 建议：aorta 订阅改单例长驻（不要每请求起），或 at least ThreadingHTTPServer 限并发 + finally 回收；重启前 pkill -9 -f dog_collector.py 并确认 ps -eL | wc -l 不持续增长。
