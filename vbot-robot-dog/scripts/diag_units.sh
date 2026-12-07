#!/bin/bash
echo "=== all units (name+active+sub) ==="
systemctl list-units --all --no-pager --plain 2>/dev/null | awk '$1 ~ /slam|lidar|perception|stereo|camera|yolo|vision|vln|locomotion|actmode|base_action|rcp/ {print $1, $3, $4}' | head -25
echo "=== actmode ==="
systemctl status actmode.service --no-pager 2>/dev/null | head -12