#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
echo "=== LowlevelAction.srv 全文 ==="
find /opt/vita/aorta/ros -name 'LowlevelAction.srv' -exec cat {} \; 2>/dev/null
echo "=== BodyAction 相关 srv ==="
find /opt/vita/aorta/ros -name '*Action*.srv' | head -20
echo "=== 有没有动作轨迹文件(csv/npy/json) ==="
find /userdata /opt/vita/aorta -maxdepth 5 -name '*.csv' -o -maxdepth 5 -name '*traj*' -o -maxdepth 5 -name '*.npy' 2>/dev/null | head -20
echo "=== 当前身体模式 ==="
timeout 8 aorta topic echo /locomotion/status --count 1 2>/dev/null | head -20
