# -*- coding: utf-8 -*-
"""重写 STATUS.md 的 15:40 段（之前的 Add-Content 在 PS5.1 下写入了转义反斜杠与乱码）。"""
import io

p = r"D:\视觉抓取\_watchdog\STATUS.md"
t = io.open(p, encoding="utf-8-sig").read()
i = t.find("## 15:40")
if i >= 0:
    t = t[:i]

block = """## 15:40 第30轮更新
- 狗端 collector 线程耗尽已确认：/tmp/dog_collector.log 有 "RuntimeError: can't start new thread"；进程在、狗本机 curl 能回真实 pose/lidar，但笔记本侧 8–12s 超时/连接重置。A 已用 scripts/restart_collector.sh 重启（线程数 1303）。
- 大屏 UI 自相矛盾已被 verify 抓到：err.patrol='15:19:18 8770 无响应' 而 age.patrol=1.66s —— 成功分支没清旧错误（bigscreen/server.py:68-73 put() 有 pop，但 dog/patrol 线程是直接赋值，漏 pop）。已写在 notes/to-B.md。
- 新证据：真机巡逻地图 8770 /api/patrol 的 map.known_cells=16142（第 15 步结束、door 仍 false）；C 的真机自建图 map_real known=13222（冻结于 15:27:58）。
- 判据新增：dog_facts.patrol_map_known（第二证据源），judge_dog_claim 在该值大于 0 时放行建图声称；claims 去重在启动时从 claims.jsonl 回填（14 条）。
- 累计造假 0 条；watcher job pwsh-1069。
"""
io.open(p, "w", encoding="utf-8").write(t.rstrip() + "\n\n" + block)
print("status rewritten, chars:", len(t) + len(block))
