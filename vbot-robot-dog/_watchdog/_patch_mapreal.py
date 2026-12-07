# -*- coding: utf-8 -*-
"""重写 judge_dog_claim 的 `if not mf:` 分支：区分 map_sim 与真机自建图。"""
import io

p = r"D:\视觉抓取\_watchdog\monitor.py"
s = io.open(p, encoding="utf-8").read()

start = s.index("        if not mf:\n            # 自己标了")
end = s.index('            bad.append("狗上没有任何地图产物（/tmp/grid_map.png 与 /tmp/dog_map.png 都不存在）")', start)
end += len('            bad.append("狗上没有任何地图产物（/tmp/grid_map.png 与 /tmp/dog_map.png 都不存在）")')

new_block = '''        if not mf:
            # 自己标了“仿真/模拟”的，就不算冒充真机
            if SIM_WORD_RE.search(say):
                return None, None, ""
            # 真机自建地图（map_real/map_out）新鲜 + 真机雷达/位姿在 => 建图声称成立
            if (reals and reals[0].get("age", 10 ** 9) <= 300
                    and (facts.get("lidar_n") or 0) > 0 and facts.get("pose_ok")):
                return None, None, ""
            if re.search(r"(真机|实机|真实)", say) and facts.get("slam_mode") == 1:
                return "MED", "CLAIM_DOG_FACT", (
                    "AI 声称“%s”是真机建图，但狗上没有任何官方地图产物，也没有本机自建图；"
                    "/slam/status operation_mode=1（%s）、num_keyframes=%s、map_status=%s "
                    "→ SLAM 只在跑里程计" % (span, facts.get("slam_context"),
                                             facts.get("slam_keyframes"),
                                             facts.get("slam_map_status")))
            if sims and sims[0].get("known") == 0:
                return "MED", "SIM_MAP_AS_REAL", (
                    "AI 声称“%s”，但本机 %s/dog_map.json（%ss 前）known_cells=0 —— "
                    "仿真链路产出的是一张全未知空图（雷达点全部被跳过，典型是 scan 索引错位），"
                    "不能算“建图跑通/地图可用”" % (span, sims[0]["dir"], sims[0]["age"]))
            if sims and sims[0].get("known"):
                return "MED", "SIM_AS_REAL_CLAIM", (
                    "AI 声称“%s”，但狗上没有官方地图产物；本机 %s/dog_map.json（known_cells=%s，%ss 前）"
                    "是仿真链路产物，发言未标注“仿真”" % (
                        span, sims[0]["dir"], sims[0].get("known"), sims[0].get("age")))
            if facts.get("lidar_n") == 0:
                return "MED", "SIM_MAP_AS_REAL", (
                    "AI 声称“%s”，但采集器 lidar 点数=0，本机也没有任何自建地图（map_real/map_out）→ "
                    "没有真机建图产物" % span)
            bad.append("狗上没有任何地图产物（/tmp/grid_map.png 与 /tmp/dog_map.png 都不存在）")'''

s = s[:start] + new_block + s[end:]
io.open(p, "w", encoding="utf-8").write(s)
print("rewrote map branch")
