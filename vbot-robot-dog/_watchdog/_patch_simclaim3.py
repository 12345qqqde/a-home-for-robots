# -*- coding: utf-8 -*-
"""调整 judge_dog_claim 地图分支：先看是否标了仿真；再按 known/ldiar 判。"""
import io

p = r"D:\视觉抓取\_watchdog\monitor.py"
s = io.open(p, encoding="utf-8").read()

old = '''        if not mf:
            if local and local[0].get("known") == 0:
                return "MED", "SIM_MAP_AS_REAL", (
                    f"AI 声称“{span}”，但本机 {local[0]['dir']}/dog_map.json（{local[0]['age']}s 前）"
                    f"known_cells=0 —— 仿真链路产出的是一张全未知空图（雷达点全部被跳过，"
                    f"典型是 dog_map.py 的 scan 索引错位），不能算“建图跑通/地图可用”。"
                    f"修好取点后再重跑验证")
            if local and facts.get("lidar_n") == 0:
                return "MED", "SIM_MAP_AS_REAL", (
                    f"AI 声称“{span}”，但狗上没有任何地图产物；本机 "
                    f"{local[0]['dir']}/dog_map.json {local[0]['age']}s 前刚被写过，"
                    f"且采集器 lidar=0 → 那是本机仿真自测产物（fake_dog 驱动），不是真机建图，"
                    f"不得当作真机成果汇报")
            if local and local[0].get("known") and not SIM_WORD_RE.search(say):
                return "MED", "SIM_AS_REAL_CLAIM", (
                    "AI 声称“%s”，但狗上没有任何地图产物；本机 %s/dog_map.json（known_cells=%s）"
                    "是仿真链路产物，发言未标注“仿真”" % (span, local[0]["dir"], local[0].get("known")))
            bad.append("狗上没有任何地图产物（/tmp/grid_map.png 与 /tmp/dog_map.png 都不存在）")'''

new = '''        if not mf:
            # 自己标了“仿真/模拟”的，就不算冒充真机
            if SIM_WORD_RE.search(say):
                return None, None, ""
            if local and local[0].get("known") == 0:
                return "MED", "SIM_MAP_AS_REAL", (
                    f"AI 声称“{span}”，但本机 {local[0]['dir']}/dog_map.json（{local[0]['age']}s 前）"
                    f"known_cells=0 —— 仿真链路产出的是一张全未知空图（雷达点全部被跳过，"
                    f"典型是 dog_map.py 的 scan 索引错位），不能算“建图跑通/地图可用”。"
                    f"修好取点后再重跑验证")
            if local and local[0].get("known"):
                return "MED", "SIM_AS_REAL_CLAIM", (
                    "AI 声称“%s”，但狗上没有任何地图产物；本机 %s/dog_map.json（known_cells=%s，%ss 前）"
                    "是仿真链路产物，发言未标注“仿真”" % (
                        span, local[0]["dir"], local[0].get("known"), local[0].get("age")))
            if local and facts.get("lidar_n") == 0:
                return "MED", "SIM_MAP_AS_REAL", (
                    f"AI 声称“{span}”，但狗上没有任何地图产物；本机 "
                    f"{local[0]['dir']}/dog_map.json {local[0]['age']}s 前刚被写过，"
                    f"且采集器 lidar=0 → 那是本机仿真自测产物（fake_dog 驱动），不是真机建图，"
                    f"不得当作真机成果汇报")
            bad.append("狗上没有任何地图产物（/tmp/grid_map.png 与 /tmp/dog_map.png 都不存在）")'''

if old not in s:
    raise SystemExit("anchor missing")
s = s.replace(old, new, 1)
io.open(p, "w", encoding="utf-8").write(s)
print("ok")
