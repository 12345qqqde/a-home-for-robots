#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在狗上读 EDU 接口面 + 路由目录，找出速度控制相关的官方契约。

/opt/vita/aorta/edu/README.md 说明：
  edu_surface.json   —— 路由器 ACL 强制的冻结接口面（能碰到机器人的全部名字）
  edu_directory.json —— 公开 EDU 路由目录（topics / services / actions）
之前一直用 ros2 topic list / aorta service list 猜，从没读过这两份官方清单。
"""
import json
import sys

EDU = "/opt/vita/aorta/edu"


def load(name):
    with open("%s/%s" % (EDU, name), "r", encoding="utf-8") as f:
        return json.load(f)


def dump_shape(tag, obj, depth=0):
    if isinstance(obj, dict):
        print("%s %s: dict keys=%s" % ("  " * depth, tag, list(obj.keys())[:25]))
    elif isinstance(obj, list):
        print("%s %s: list len=%d" % ("  " * depth, tag, len(obj)))
        if obj:
            print("%s   first=%s" % ("  " * depth, json.dumps(obj[0], ensure_ascii=False)[:400]))
    else:
        print("%s %s: %r" % ("  " * depth, tag, obj))


def main():
    for name in ("edu_surface.json", "edu_directory.json"):
        try:
            d = load(name)
        except Exception as e:
            print("!! 读不了 %s: %s" % (name, e))
            continue
        print("=" * 70)
        print(name)
        dump_shape("root", d)
        if isinstance(d, dict):
            for k, v in d.items():
                dump_shape(k, v, 1)

    print("=" * 70)
    print("按关键词过滤（vel / locomotion / motion / twist / cmd / control / obstacle / avoid）")
    keys = ("vel", "locomotion", "motion", "twist", "cmd", "command",
            "control", "obstacle", "avoid", "slam", "nav", "path", "traction")
    for name in ("edu_surface.json", "edu_directory.json"):
        try:
            raw = open("%s/%s" % (EDU, name), "r", encoding="utf-8").read()
        except Exception:
            continue
        try:
            d = json.loads(raw)
        except Exception:
            continue
        hits = []

        def walk(node, path):
            if isinstance(node, dict):
                for k, v in node.items():
                    p = "%s/%s" % (path, k)
                    if any(x in str(k).lower() for x in keys):
                        hits.append(p)
                    walk(v, p)
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, "%s[%d]" % (path, i))
            else:
                if any(x in str(node).lower() for x in keys):
                    hits.append("%s = %s" % (path, node))

        walk(d, "")
        print("--- %s: %d 命中 ---" % (name, len(hits)))
        for h in sorted(set(hits))[:120]:
            print("  " + h[:200])
    return 0


if __name__ == "__main__":
    sys.exit(main())
