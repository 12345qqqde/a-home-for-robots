import io
scr = r'''#!/bin/bash
source /tmp/dog_env.sh 2>/dev/null
echo "=== systemd slam/nav/lidar ==="
systemctl list-units --all --no-pager 2>/dev/null | grep -i -e slam -e nav -e lidar | head -10
echo "=== docker ==="
docker ps --format '{{.Names}} {{.Status}}' 2>/dev/null | head -5
echo "=== recent err log ==="
journalctl --no-pager -n 300 -p err 2>/dev/null | tail -6
echo "=== edu help ==="
/opt/vita/aorta/bin/aorta edu --help 2>&1 | head -14
echo "=== app list ==="
/opt/vita/aorta/bin/aorta edu app list 2>&1 | head -12
'''
io.open(r"_dog_probe_run.sh", "w", encoding="utf-8", newline="\n").write(scr)
print("written")
