import io
scr = r'''#!/bin/bash
echo "=== whoami/sudo ==="
whoami; sudo -n true 2>&1 && echo "sudo: passwordless OK" || echo "sudo: needs password"
echo "=== vita_slam status ==="
systemctl status vita_slam.service --no-pager -l 2>&1 | head -14
echo "=== lidar status ==="
systemctl status lidar.service --no-pager -l 2>&1 | head -12
'''
io.open(r"_dog_probe2.sh", "w", encoding="utf-8", newline="\n").write(scr)
