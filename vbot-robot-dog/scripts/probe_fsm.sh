#!/bin/bash
# 查厂商 locomotion 的服务清单与 run_mode 取值，找「让 FSM 别自己乱走」的办法。
# 用法：bash /tmp/probe_fsm.sh
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
source /userdata/vbot/robot_dog/env.sh 2>/dev/null

echo "=== ROS_LOCALHOST_ONLY=$ROS_LOCALHOST_ONLY  RMW=$RMW_IMPLEMENTATION  DOMAIN=$ROS_DOMAIN_ID ==="
echo
echo "=== service list ==="
timeout 25 ros2 service list 2>&1 | head -60
echo
echo "=== locomotion 相关 service 的类型 ==="
for s in $(timeout 25 ros2 service list 2>/dev/null | grep -i -E 'locomotion|run_mode|control|action|stand|pose|power'); do
  t=$(timeout 8 ros2 service type "$s" 2>/dev/null)
  echo "$s  ->  $t"
done
echo
echo "=== locomotion 相关 topic ==="
timeout 25 ros2 topic list 2>&1 | grep -i -E 'locomotion|vel|fsm|state|action' | head -40
