#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""巡检大脑状态速览：是否在跑 / 姿态 / 安全判定 / 最近日志 / 位移。"""
import json
import sys
import urllib.request

OP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(u, t=12):
    return json.loads(OP.open(u, timeout=t).read())


p = get("http://127.0.0.1:8770/api/patrol")
print("running=%s state=%s step=%s mode=%s nav_mode=%s" % (
    p.get("running"), p.get("state"), p.get("step"), p.get("mode"), p.get("nav_mode")))
print("goal=%s" % (p.get("goal"),))
print("displacement=%s  visited_cells=%s  scan_accum=%s" % (
    p.get("displacement"), p.get("visited_cells"), p.get("scan_accum")))
print("start_pose=%s end_pose=%s" % (p.get("start_pose"), p.get("end_pose")))
print("last_safety=%s" % json.dumps(p.get("last_safety"), ensure_ascii=False)[:400])
print("data_age=%s" % json.dumps(p.get("data_age")))
print("nav=%s" % json.dumps(p.get("nav"), ensure_ascii=False)[:300])
print("plan_target=%s plan_len=%s queue=%s" % (
    p.get("plan_target"), len(p.get("plan_path") or []),
    json.dumps(p.get("plan_queue"), ensure_ascii=False)[:200]))
print("--- 最近 8 条日志 ---")
for e in (p.get("log") or [])[-8:]:
    print(" ", json.dumps(e, ensure_ascii=False)[:260])
print("--- 最近 4 条 trace ---")
for e in (p.get("trace") or [])[-4:]:
    print(" ", json.dumps(e, ensure_ascii=False)[:300])
try:
    b = get("http://127.0.0.1:8770/api/brief")
    lo = b.get("locomotion") or {}
    print("=== 狗 === posture=%s battery=%s charge=%s" % (
        lo.get("posture"), b.get("battery"), lo.get("charging")))
    print("locomotion keys=%s" % list(lo.keys())[:14])
except Exception as e:
    print("brief ERR", e)
