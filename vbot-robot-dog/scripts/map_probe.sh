#!/bin/bash
source /tmp/dog_env.sh 2>/dev/null
echo "=== topic info ==="
aorta topic info /slam/grid_map/compressed 2>&1 | head -20
echo "=== python zenoh ==="
python3 -c "import zenoh; print('zenoh OK', zenoh.__version__)" 2>&1 | tail -2
python3 -c "import aortic; print('aortic OK')" 2>&1 | tail -1
echo "=== zenoh py pkgs ==="
find /opt/vita -maxdepth 6 -name "zenoh*" -o -maxdepth 6 -name "aortic*" 2>/dev/null | grep -i python | head -6
ls /opt/vita/aorta/ros/lib/python3.10/site-packages 2>/dev/null | head -20