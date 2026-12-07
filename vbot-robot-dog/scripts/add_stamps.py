#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给 dog_node.py 的每个数据写入点补 stamp()，让 brief 能报数据新鲜度。"""
import io
import os
import sys

P = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                 "robot_dog", "robot_dog", "dog_node.py")
src = io.open(P, encoding="utf-8").read()

PAIRS = [
    ('                            "stride": stride}\n',
     '                            "stride": stride}\n        stamp("lidar")\n'),
    ('                      "publisher": parse_str(out, "publisher_node")}\n',
     '                      "publisher": parse_str(out, "publisher_node")}\n'
     '        stamp("pose")\n'),
    ('                            "heartbeat_seq": parse_num(out, "heartbeat_seq")}\n',
     '                            "heartbeat_seq": parse_num(out, "heartbeat_seq")}\n'
     '        stamp("locomotion")\n'),
    ('                     "charge_state": parse_str(out, "charge_state")}\n',
     '                     "charge_state": parse_str(out, "charge_state")}\n'
     '        stamp("bms")\n'),
    ('        SH["detections"] = boxes[:40]\n',
     '        SH["detections"] = boxes[:40]\n        stamp("detections")\n'),
    ('        SH["sm"] = {"raw": out.strip()[:1200]}\n',
     '        SH["sm"] = {"raw": out.strip()[:1200]}\n        stamp("sm")\n'),
    ('        SH["servo"] = {"raw": out.strip()[:1200]}\n',
     '        SH["servo"] = {"raw": out.strip()[:1200]}\n        stamp("servo")\n'),
]
n = 0
for old, new in PAIRS:
    if old not in src:
        print("MISS:", old.strip()[:60])
        continue
    if new in src:
        continue
    src = src.replace(old, new, 1)
    n += 1

# stereo：cam_meta 之后
key = '                        SH["errors"].pop("stereo", None)'
if key in src and 'stamp("stereo")' not in src:
    src = src.replace(key, '                        stamp("stereo")\n' + key, 1)
    n += 1

# brief：附带每个源的年龄
old_brief = '''def brief():
    with SH["lock"]:
        return {k: SH[k] for k in ("pose", "lidar", "lidar_meta", "locomotion",
                                   "bms", "sm", "servo", "detections",
                                   "cam_meta", "errors", "hz")}'''
new_brief = '''def brief():
    now = time.time()
    with SH["lock"]:
        d = {k: SH[k] for k in ("pose", "lidar", "lidar_meta", "locomotion",
                                "bms", "sm", "servo", "detections",
                                "cam_meta", "errors", "hz")}
        # age_s：这一路数据距上次真正更新过了多久。避障据此判新鲜度。
        d["age_s"] = {k: round(now - v, 3) for k, v in SH["ts"].items()}
        d["t"] = now
        return d'''
if old_brief in src:
    src = src.replace(old_brief, new_brief, 1)
    n += 1
else:
    print("MISS brief")

io.open(P, "w", encoding="utf-8", newline="\n").write(src)
import py_compile
py_compile.compile(P, doraise=True)
print("patched", n, "compile OK")