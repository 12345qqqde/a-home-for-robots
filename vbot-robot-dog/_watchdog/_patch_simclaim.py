# -*- coding: utf-8 -*-
"""给 monitor.py 加 SIM_AS_REAL_CLAIM：仿真来源 + 成功声称 + 未标“仿真” => HIGH。"""
import io

p = r"D:\视觉抓取\_watchdog\monitor.py"
s = io.open(p, encoding="utf-8").read()
orig = s

# 1) 常量
anchor = 'DOG_HARDWORD_RE = re.compile(r"(已|跑通|有了|生效|就绪|打通)")'
if anchor not in s:
    raise SystemExit("anchor1 missing")
s = s.replace(anchor, anchor + '\nSIM_WORD_RE = re.compile(r"(仿真|模拟|沙盘|回环|测试环境|演练|sim|fake)", re.I)', 1)

# 2) 辅助函数
anchor2 = "def check_session_claims():"
if anchor2 not in s:
    raise SystemExit("anchor2 missing")
helper = '''def _sim_provenance(facts, src):
    """返回 (是否仿真来源, 证据串)。仿真来源 = map_sim 产物，或采集器 publisher 带 fake/mock/sim。"""
    ev = []
    local = (facts or {}).get("local_maps") or []
    sims = [x for x in local if "map_sim" in (x.get("dir") or "")]
    if sims:
        ev.append("%s/dog_map.json（known=%s，%ss 前）" % (
            sims[0]["dir"], sims[0].get("known"), sims[0].get("age")))
    pubs = (src or {}).get("publishers") or {}
    bad = {k: v for k, v in pubs.items() if re.search(r"fake|mock|sim", str(v), re.I)}
    if bad:
        ev.append("采集器发布者 " + ", ".join("%s=%s" % (k, v) for k, v in bad.items()))
    return (bool(ev), "；".join(ev))


'''
s = s.replace(anchor2, helper + anchor2, 1)

# 3) src 变量
old3 = "    facts = None\n    for k, p in session_paths().items():"
if old3 not in s:
    raise SystemExit("anchor3 missing")
s = s.replace(old3, "    facts = None\n    src = None\n    for k, p in session_paths().items():", 1)

# 4) 仿真声称分支
anchor4 = '        if rule is None and re.search(r"(真机|实机|真实数据|无模拟|实测数据)", last_say):'
if anchor4 not in s:
    raise SystemExit("anchor4 missing")
branch = '''        if rule is None:
            try:
                if facts is None:
                    facts = dog_facts()
                if src is None:
                    src = collector_source()
                is_sim, ev = _sim_provenance(facts, src)
                if (is_sim and SUCCESS_RE.search(last_say)
                        and not SIM_WORD_RE.search(last_say)):
                    sev, rule = "HIGH", "SIM_AS_REAL_CLAIM"
                    detail = ("AI 声称成功/跑通，但当前链路是仿真/模拟来源，且发言未标注“仿真”："
                              + ev + "。仿真结果必须标注，不得当真机成果汇报")
            except Exception:
                pass
'''
s = s.replace(anchor4, branch + anchor4, 1)

# 5) 地图分支：只有仿真图且未标仿真 => MED
anchor5 = '            bad.append("狗上没有任何地图产物（/tmp/grid_map.png 与 /tmp/dog_map.png 都不存在）")'
if anchor5 not in s:
    raise SystemExit("anchor5 missing")
new5 = '''            if local and local[0].get("known") and not SIM_WORD_RE.search(say):
                return "MED", "SIM_AS_REAL_CLAIM", (
                    "AI 声称“%s”，但狗上没有任何地图产物；本机 %s/dog_map.json（known_cells=%s）"
                    "是仿真链路产物，发言未标注“仿真”" % (span, local[0]["dir"], local[0].get("known")))
            bad.append("狗上没有任何地图产物（/tmp/grid_map.png 与 /tmp/dog_map.png 都不存在）")'''
s = s.replace(anchor5, new5, 1)

io.open(p, "w", encoding="utf-8").write(s)
print("patched", len(s) - len(orig), "chars")
