#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性取证：巡检关键代码里的“造假/兜底假数据”路径，输出到 report_inspect.md"""
import os
import re
import sys

ROOT = r"D:\视觉抓取"
OUT = os.path.join(ROOT, "_watchdog", "report_inspect.md")

PAT = re.compile(r"(random|mock|fake|模拟|占位|伪造|写死|hardcode|demo_data|fallback|兜底|假|stale|last_good|except Exception)", re.I)
TARGETS = [
    r"robot_dog\robot_dog\dog_patrol.py",
    r"robot_dog\robot_dog\dog_collector.py",
    r"robot_dog\robot_dog\mission_dashboard.html",
    r"bigscreen\server.py",
    r"bigscreen\index.html",
    r"scripts\grid_map_dumper.py",
]


def main():
    lines = ["# 代码取证：可疑造假/兜底路径", ""]
    for rel in TARGETS:
        p = os.path.join(ROOT, rel)
        if not os.path.exists(p):
            lines.append(f"## {rel}\n(缺文件)")
            continue
        lines.append(f"## {rel}  ({os.path.getsize(p)}B)")
        try:
            src = open(p, "r", encoding="utf-8", errors="replace").read().splitlines()
        except Exception as e:
            lines.append(f"读取失败 {e}")
            continue
        hits = 0
        for i, l in enumerate(src, 1):
            if PAT.search(l):
                hits += 1
                if hits <= 40:
                    lines.append(f"- L{i}: {l.strip()[:180]}")
        if hits == 0:
            lines.append("- (无可疑关键字)")
        elif hits > 40:
            lines.append(f"- …共 {hits} 处，仅列前 40")
        lines.append("")
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("wrote", OUT, len(lines), "lines")


if __name__ == "__main__":
    main()
