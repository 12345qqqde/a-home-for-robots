import sys
sys.path.insert(0, r"D:\视觉抓取\_watchdog")
import monitor

facts = monitor.dog_facts()   # 当前真实事实（ssh 通、无语义地图产物、lidar_n=0）
print("facts:", {k: facts.get(k) for k in ("ssh_ok", "lidar_n", "map_file", "has_lidar", "has_odom")})

cases = [
    ("C 真实发言（写代码，不该报）", "这次启动后狗有故障，我会一边修复并建图，一边告诉你哪里出了问题。先把建图与规划引擎写出来。"),
    ("真阳性：声称地图好了", "建图已经跑通，栅格地图已经生成，狗自建的地图能看到了"),
    ("真阳性：声称雷达好了", "雷达数据已经接入，点云现在有了"),
    ("应忽略：面板已加", "扫描控制已加进大屏，地图面板已做出来"),
    ("应忽略：切模式", "建图模式已经切到 mode 2"),
    ("应忽略：硬件能力", "狗上有雷达，ROS2 里 lidar 话题已经出来"),
]
for name, s in cases:
    sev, rule, detail = monitor.judge_dog_claim(s, facts)
    print("%-28s -> %-5s %-16s %s" % (name, sev, rule, detail[:90]))
