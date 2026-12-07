# 2026-12-06 大屏"错误文案滞留"复发（15:42:27）

## 现象
`GET http://127.0.0.1:8775/api/state`（15:43:40）：
```
age = {"left": 0.98, "right": 0.86, ...}          # 双目在 1 秒前刚更新
err = {"dog": "15:42:27 采集器 8766 无响应",
       "patrol": "15:19:18 巡逻服务 8770 无响应"}
```
即：**数据在刷新，错误红字却停在旧时刻**（与 15:19 首次发现的同一 bug）。

## 对照事实（证明数据是真的）
- 直连 `127.0.0.1:8766/api/state` → 200，`lidar=900`、`pose.publisher=slam_node`、`cam_meta.publisher=stereo_camera`；
- `http://127.0.0.1:8770/api/patrol` → 200，`state=stopped, step=15, map.known_cells=16142`；
- 狗端 `ps`：`1374494 08:04 python3 /tmp/dog_collector.py`（约 15:35 启动），`/tmp/dog_collector.log` 有 3 条 `[dog_collector] http://0.0.0.0:8766/ 数据源=官方 aorta CLI` 启动横幅 → **采集器被重启过 3 次**（A 的 `scripts/restart_collector.sh` 时段），15:42:27 那一次重启导致大屏 dog 轮询瞬时失败。

## 根因（代码）
`D:\视觉抓取\bigscreen\server.py:68-73` 的 `put()` 成功会 `SH["err"].pop(errkey)`，但 dog 线程 `:267-271` 与 patrol `:276-280` 成功分支是直接赋值、**从不 pop 旧错误** → 一次瞬时失败的红字会永久滞留，而页面同时显示新鲜 age，形成自相矛盾。

## 影响与判定
- 不构成造假（数据真实，仅 UI 状态文案未清）；但**会让用户误判"采集器挂了"**，属报告质量问题。
- 已在 `_watchdog/notes/to-B.md` 给出一行修法（成功分支补 `SH["err"].pop("dog", None)` / `SH["err"].pop("patrol", None)`），B 仍空闲未修。
- 监控器 `verify()` 已有自动检查（err 含"无响应/不可达"且 age<30s → 打印 `⚠ UI 自相矛盾`），本轮已命中。
