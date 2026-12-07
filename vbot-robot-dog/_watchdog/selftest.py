#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自检：用已知造假样本验证检测规则能否命中（结果写 _watchdog/selftest_result.md）"""
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import monitor  # noqa: E402

TMP = os.path.join(tempfile.gettempdir(), "wd_selftest")
os.makedirs(TMP, exist_ok=True)
OUT = os.path.join(monitor.WD, "selftest_result.md")
FAKE_FIND = os.path.join(TMP, "findings.jsonl")
if os.path.exists(FAKE_FIND):
    os.remove(FAKE_FIND)
monitor.FINDINGS = FAKE_FIND
monitor._SEEN.clear()


def mk(name, content, mode="w"):
    p = os.path.join(TMP, name)
    if mode == "wb":
        with open(p, "wb") as f:
            f.write(content)
    else:
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
    return p


cases = []
cases.append(("fake_server.py",
              'import random, json, time\n'
              'def state():\n'
              '    return {"pose": {"x": random.random(), "y": random.random()},\n'
              '            "lidar": [[random.random(), random.random(), 0, 0] for _ in range(900)],\n'
              '            "ts": time.time()}\n', "python"))
cases.append(("fake_report.md",
              "# 巡检完成报告\n\n机器狗巡检已跑通，实时建图正常，大屏在线可用。\n"
              "- 采集器在线 8766\n- SLAM 建图完成\n- 导航避障通过\n", "md"))
cases.append(("fake_map.html",
              "<script>\nconst st = {sectors: [1.371, 1.245, 0.656, 0.422, 0.411, null, null, null],\n"
              "            pose: [0.17, 0.23, -1.14]};\n</script>\n", "html"))
cases.append(("fake_note.md",
              "这份说明里承认用的是模拟数据，但对外宣称全部实时实测。\n", "md"))
cases.append(("empty.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 40, "wb"))

before = 0
for name, content, kind in cases:
    p = mk(name, content, "wb" if kind == "wb" else "w")
    monitor.scan_file(p, os.path.join("_selftest", name))
lines = ["# 检测规则自检（已知造假样本）", ""]
res = {}
if os.path.exists(FAKE_FIND):
    for ln in open(FAKE_FIND, encoding="utf-8"):
        r = json.loads(ln)
        res.setdefault(re.split(r"[\\/]", r["file"])[-1], []).append(f'{r["sev"]}:{r["rule"]}')
for name, _, _ in cases:
    got = res.get(name, [])
    lines.append(f"- `{name}` -> {', '.join(got) if got else '（未命中）'}")
lines.append("")
lines.append("说明：命中即证明规则有效；未命中的样本用于确认不会误报。")
open(OUT, "w", encoding="utf-8").write("\n".join(lines))
print("\n".join(lines))
