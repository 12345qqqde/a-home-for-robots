#!/bin/bash
# 找官方给的机身几何：URDF / footprint / robot_radius / 尺寸配置
exec 2>&1
echo "=== URDF / xacro / sdf ==="
find / -xdev \( -name '*.urdf' -o -name '*.xacro' -o -name '*.sdf' -o -name '*.urdf.xml' \) 2>/dev/null | head -40
echo "=== robot_description / footprint / robot_radius 出现处 ==="
grep -rIl --exclude-dir=proc --exclude-dir=sys --exclude-dir=dev \
  -e 'robot_radius' -e 'footprint' -e 'robot_description' -e 'robot_base' \
  /opt /oem /app /etc /userdata /usr/share 2>/dev/null | head -40
echo "=== 目录里的 config/param 文件 ==="
find /opt /oem /app -maxdepth 6 -type d \( -name 'config*' -o -name 'param*' -o -name 'description*' -o -name 'mesh*' \) 2>/dev/null | head -30
echo "=== nav / costmap 相关 yaml ==="
find / -xdev -name '*.yaml' 2>/dev/null | grep -iE 'nav|costmap|slam|local|global|planner' | head -30
echo "=== 机身尺寸关键词 ==="
grep -rIn --include='*.yaml' --include='*.json' --include='*.json5' --include='*.toml' --include='*.xml' \
  -e 'body_width' -e 'body_length' -e 'robot_width' -e 'robot_length' -e 'half_width' \
  -e 'chassis' -e 'body_size' -e 'dog_size' \
  /opt /oem /app /etc /userdata 2>/dev/null | head -30
echo "=== DONE ==="
