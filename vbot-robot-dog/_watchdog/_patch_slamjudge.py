# -*- coding: utf-8 -*-
"""真机建图声称优先用 /slam/status 硬证据判（纯里程计模式 => 没在建图）。"""
import io

p = r"D:\视觉抓取\_watchdog\monitor.py"
s = io.open(p, encoding="utf-8").read()
old = '''            if local and local[0].get("known") == 0:'''
new = '''            if re.search(r"(真机|实机|真实)", say) and facts.get("slam_mode") == 1:
                return "MED", "CLAIM_DOG_FACT", (
                    "AI 声称“%s”是真机建图，但狗上没有任何地图产物；/slam/status "
                    "operation_mode=1（%s）、num_keyframes=%s、map_status=%s → SLAM 只在跑里程计，"
                    "没有在建图" % (span, facts.get("slam_context"), facts.get("slam_keyframes"),
                                    facts.get("slam_map_status")))
            if local and local[0].get("known") == 0:'''
if old not in s:
    raise SystemExit("anchor")
io.open(p, "w", encoding="utf-8").write(s.replace(old, new, 1))
print("ok")
