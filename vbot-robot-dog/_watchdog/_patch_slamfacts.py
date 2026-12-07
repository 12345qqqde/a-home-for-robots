# -*- coding: utf-8 -*-
"""dog_facts 增加 /slam/status 采集；建图声称增加“纯里程计模式”硬证据。"""
import io

p = r"D:\视觉抓取\_watchdog\monitor.py"
s = io.open(p, encoding="utf-8").read()
orig = s

old = '''    "echo '===MAPFILE==='; stat -c '%s %Y %n' /tmp/grid_map.png /tmp/grid_map.json /tmp/dog_map.png /tmp/dog_map.json 2>/dev/null"'''
new = '''    "echo '===SLAM==='; timeout 10 /opt/vita/aorta/bin/aorta topic echo /slam/status --count 1 2>/dev/null | head -30; "
    "echo '===MAPFILE==='; stat -c '%s %Y %n' /tmp/grid_map.png /tmp/grid_map.json /tmp/dog_map.png /tmp/dog_map.json 2>/dev/null"'''
if old not in s:
    raise SystemExit("anchor1")
s = s.replace(old, new, 1)

# 解析 SLAM 段
old2 = '''        for ln in sec.get("MAPFILE", []):'''
new2 = '''        slam_txt = "\\n".join(sec.get("SLAM", []))
        if slam_txt.strip():
            for key, name in (("operation_mode", "slam_mode"),
                              ("map_status", "slam_map_status"),
                              ("loc_status", "slam_loc_status"),
                              ("num_keyframes", "slam_keyframes"),
                              ("context", "slam_context")):
                m = re.search(rf"^{key}:\\s*(.+?)\\s*$", slam_txt, re.M)
                if m:
                    v = m.group(1).strip().strip('"')
                    try:
                        v = int(v)
                    except Exception:
                        pass
                    f[name] = v
        for ln in sec.get("MAPFILE", []):'''
if old2 not in s:
    raise SystemExit("anchor2")
s = s.replace(old2, new2, 1)

# 建图声称：纯里程计模式 + 无关键帧 => bad
old3 = '''        if facts.get("lidar_n") == 0:
            bad.append("采集器 lidar 点数=0（雷达数据一条都没有，栅格无从产生）")'''
new3 = '''        if facts.get("slam_mode") == 1 and facts.get("slam_keyframes") in (0, None):
            bad.append("SLAM 处于纯里程计模式（/slam/status operation_mode=1, "
                       "num_keyframes=%s, current_map_name 为空），没有在建图" % facts.get("slam_keyframes"))
        if facts.get("lidar_n") == 0:
            bad.append("采集器 lidar 点数=0（雷达数据一条都没有，栅格无从产生）")'''
if old3 not in s:
    raise SystemExit("anchor3")
s = s.replace(old3, new3, 1)

io.open(p, "w", encoding="utf-8").write(s)
print("patched", len(s) - len(orig))
