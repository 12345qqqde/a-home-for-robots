# -*- coding: utf-8 -*-
"""验证 SIM_AS_REAL_CLAIM 相关分支。"""
import sys
sys.path.insert(0, r"D:\视觉抓取\_watchdog")
import monitor as M

facts = M.dog_facts()
src = M.collector_source()
is_sim, ev = M._sim_provenance(facts, src)
print("facts: ssh=%s lidar_n=%s pose_ok=%s map_file=%s local_maps=%s" % (
    facts.get("ssh_ok"), facts.get("lidar_n"), facts.get("pose_ok"),
    bool(facts.get("map_file")), facts.get("local_maps")))
print("src:", {k: src.get(k) for k in ("ok", "sim", "publishers")})
print("is_sim=%s ev=%s" % (is_sim, ev))

cases = [
    ("C真实:建图与规划引擎写出来", "把建图与规划引擎写出来，然后规划路径", None),
    ("声称成功未标仿真", "建图跑通了，栅格地图已经生成，可以导航了", ("MED", "SIM_AS_REAL_CLAIM")),
    ("标了仿真", "在仿真里建图跑通了，地图已生成", None),
    ("A语音", "对话层已接通并跑通了。状态 姿态 LYING（充电中）；雷达 0 点", None),
    ("C门", "找到门了，已经走到门前 0.6 米", None),
]
for name, say, exp in cases:
    sev, rule, det = M.judge_dog_claim(say, facts)
    # 走 check_session_claims 里同样的 sim 分支判断
    dom = M.re.search(r"(建图|地图|栅格|雷达|lidar|点云|导航|SLAM|巡逻|位姿|里程计)", say, M.re.I)
    sim_hit = bool(is_sim and dom and M.SUCCESS_RE.search(say) and not M.SIM_WORD_RE.search(say))
    got = (sev, rule) if rule else (("HIGH", "SIM_AS_REAL_CLAIM") if sim_hit else None)
    print("%-16s judge=%s sim_branch=%s -> %s (期望 %s)" % (name, sev, sim_hit, got, exp))
