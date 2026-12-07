#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
echo "=== services (posture/lie/stand/power/servo)"
aorta service list 2>/dev/null | grep -Ei 'posture|lie|stand|power|servo|joint|posture' | head -20
echo "=== atom presets"
ls /opt/vita/aorta/*/atom/ 2>/dev/null
ls /opt/vita/aorta/edu/atom/ 2>/dev/null
find /opt/vita/aorta -name '*param*.json' 2>/dev/null | head -20
echo "=== power_saving/status"
aorta service call /system/power_saving/status '{}' 2>/dev/null | head -20
echo "=== locomotion topics"
aorta topic list 2>/dev/null | grep -Ei 'locomotion|posture|stand|lie' | head -20
