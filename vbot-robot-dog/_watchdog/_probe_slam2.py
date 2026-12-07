# -*- coding: utf-8 -*-
"""SLAM status 全量 + aorta 侧 grid/odom 频率。"""
import subprocess

script = """source /tmp/dog_env.sh 2>/dev/null
A=/opt/vita/aorta/bin/aorta
echo ===STATUS_FULL===
timeout 10 $A topic echo /slam/status --count 1 2>/dev/null | head -40
echo ===AORTA_GRID_HZ===
timeout 8 $A topic hz /slam/grid_map/compressed 2>&1 | head -5
echo ===AORTA_ODOM_HZ===
timeout 8 $A topic hz /odometry 2>&1 | head -5
echo ===AORTA_POSES_HZ===
timeout 8 $A topic hz /perception/poses 2>&1 | head -5
echo ===QUERY2===
timeout 10 $A service call /slam/query_map '{"max_points":20000,"hor_fov_deg":120.0,"ver_fov_deg":90.0}' 2>&1 | head -12
""".replace("\r\n", "\n").encode("utf-8")

r = subprocess.run(["ssh", "dog", "bash -s"], input=script,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
print(r.stdout.decode("utf-8", "replace")[-3200:])
