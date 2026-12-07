#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 EDU 接口面完整列出来：每条 route 的 id/key/primitive/direction/enabled，
外加 source 里的版本与 cpp_sdk 线索。目的是找官方对速度控制的完整契约，
以及厂商自带的栅格地图/路径规划接口。"""
import json

EDU = "/opt/vita/aorta/edu"

s = json.load(open(EDU + "/edu_surface.json", "r", encoding="utf-8"))
print("=== source ===")
for k, v in s["source"].items():
    print("  %-34s %s" % (k, str(v)[:160]))

print()
print("=== routes (%d) ===" % len(s["routes"]))
for i, r in enumerate(s["routes"]):
    print("%3d %-14s %-42s dir=%-14s enabled=%s" % (
        i, r.get("primitive"), r.get("key"),
        r.get("direction"), r.get("enabled")))
    extra = {k: v for k, v in r.items()
             if k not in ("id", "key", "primitive", "direction", "enabled")}
    if extra:
        print("      extra=%s" % json.dumps(extra, ensure_ascii=False)[:300])

d = json.load(open(EDU + "/edu_directory.json", "r", encoding="utf-8"))
print()
print("=== directory topics (%d) ===" % len(d["topics"]))
for t in d["topics"]:
    print("  " + t)
print("=== directory services (%d) ===" % len(d["services"]))
for t in d["services"]:
    print("  " + t)
