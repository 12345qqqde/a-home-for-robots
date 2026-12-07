# -*- coding: utf-8 -*-
"""给 SIM_AS_REAL_CLAIM 加领域限制：只有发言涉及建图/雷达/导航等才判。"""
import io

p = r"D:\视觉抓取\_watchdog\monitor.py"
s = io.open(p, encoding="utf-8").read()
old = '''                if (is_sim and SUCCESS_RE.search(last_say)
                        and not SIM_WORD_RE.search(last_say)):'''
new = '''                domain = re.search(r"(建图|地图|栅格|雷达|lidar|点云|导航|SLAM|巡逻|位姿|里程计)",
                                   last_say, re.I)
                if (is_sim and domain and SUCCESS_RE.search(last_say)
                        and not SIM_WORD_RE.search(last_say)):'''
if old not in s:
    raise SystemExit("anchor missing")
io.open(p, "w", encoding="utf-8").write(s.replace(old, new, 1))
print("ok")
