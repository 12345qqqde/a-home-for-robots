# -*- coding: utf-8 -*-
"""在狗上实测 SLAM 产物（bytes 模式避免 Windows 换行翻译）。"""
import subprocess

script = """source /tmp/dog_env.sh 2>/dev/null
A=/opt/vita/aorta/bin/aorta
echo ===QUERY_MAP===
timeout 12 $A service call /slam/query_map '{"max_points":20000,"hor_fov":120.0,"ver_fov":90.0}' 2>&1 | head -28
echo ===GRID_HZ_ROS2===
source /opt/vita/ros/humble/setup.bash
source /opt/vita/aorta/ros/local_setup.bash
export ROS_DOMAIN_ID=178
timeout 8 ros2 topic hz /slam/grid_map/compressed 2>&1 | head -4
echo ===ODOM_HZ===
timeout 6 ros2 topic hz /odometry 2>&1 | head -3
echo ===STATUS_TOPIC===
timeout 8 $A topic echo /slam/status --count 1 2>/dev/null | head -12
echo ===MAPFILES===
ls -la /tmp/grid_map.png /tmp/dog_map.png /tmp/dog_map.json 2>&1
""".replace("\r\n", "\n").encode("utf-8")

r = subprocess.run(["ssh", "dog", "bash -s"], input=script,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
out = r.stdout.decode("utf-8", "replace")
err = r.stderr.decode("utf-8", "replace")
print(out[-3000:])
print("STDERR:", err[:200])
