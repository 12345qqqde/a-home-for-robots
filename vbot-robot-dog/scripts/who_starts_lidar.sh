#!/bin/bash
echo "=== 谁拉起 lidar.service ==="
systemctl list-dependencies --reverse lidar.service --no-pager 2>&1 | head -20
echo
echo "=== lidar unit 全文 ==="
systemctl cat lidar.service --no-pager 2>&1 | head -30
echo
echo "=== 有没有 user 级单元 / polkit 放行 ==="
systemctl --user list-units --no-pager 2>&1 | head -8
ls /etc/polkit-1/localauthority/ 2>&1 | head
ls /etc/polkit-1/rules.d/ 2>&1 | head
echo
echo "=== vbot 能写的 app 目录 ==="
ls -ld /app /app_param /userdata /userdata/vbot 2>&1
echo
echo "=== 谁在 18:18 停了它（journal 需要权限，试 last） ==="
journalctl -u lidar.service --no-pager -n 12 2>&1 | head -14