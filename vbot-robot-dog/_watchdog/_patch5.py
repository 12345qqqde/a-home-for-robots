# -*- coding: utf-8 -*-
"""把巡逻服务(8770)自己维护的真机地图计数并入 dog_facts，避免把“真机自建图”判成无证据。"""
import io

p = r"D:\视觉抓取\_watchdog\monitor.py"
s = io.open(p, encoding="utf-8").read()
n = 0

# 1) 默认结构加字段
old = '"map_file": None, "map_file_age": None, "local_maps": [], "error": None}'
if old in s:
    s = s.replace(old, '"map_file": None, "map_file_age": None, "local_maps": [],\n                     "patrol_map_known": None, "patrol_state": None, "error": None}', 1)
    n += 1

# 2) 解析完 ssh 输出后、写缓存前，补一次本地 8770 查询
anchor = '    f["error"] = None'
if anchor in s:
    add = '''    f["patrol_map_known"] = None
    f["patrol_state"] = None
    try:
        import urllib.request
        pj = json.loads(urllib.request.urlopen(
            "http://127.0.0.1:8770/api/patrol", timeout=4).read(200000).decode("utf-8"))
        pm = pj.get("map") or {}
        f["patrol_map_known"] = int(pm.get("known_cells") or 0) or None
        f["patrol_state"] = pj.get("state")
    except Exception:
        pass
'''
    s = s.replace(anchor, add + anchor, 1)
    n += 1

# 3) judge：巡逻自建真机图也算证据
old = '''            if (reals and reals[0].get("age", 10 ** 9) <= 900
                    and (facts.get("lidar_n") or 0) > 0 and facts.get("pose_ok")):
                return None, None, ""'''
new = '''            if (reals and reals[0].get("age", 10 ** 9) <= 900
                    and (facts.get("lidar_n") or 0) > 0 and facts.get("pose_ok")):
                return None, None, ""
            if (facts.get("patrol_map_known") or 0) > 0:
                return None, None, ""'''
if old in s:
    s = s.replace(old, new, 1)
    n += 1

io.open(p, "w", encoding="utf-8").write(s)
print("patches:", n)
