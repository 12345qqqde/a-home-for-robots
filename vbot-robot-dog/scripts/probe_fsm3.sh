#!/bin/bash
# 查 RuntimeControlCommand / RuntimeControlOutcome / ServiceStatus 枚举值，
# 以及 locomotion status 里 posture/motion 的枚举含义。
# 用法：bash /tmp/probe_fsm3.sh
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
source /userdata/vbot/robot_dog/env.sh 2>/dev/null

for m in aorta_msgs/msg/RuntimeControlCommand aorta_msgs/msg/RuntimeControlOutcome \
         aorta_msgs/msg/ServiceStatus; do
  echo "=== $m ==="
  timeout 12 ros2 interface show "$m" 2>&1 | head -40
  echo
done

echo "=== LocomotionStatus 完整定义（看 posture/motion/current_action/source 枚举）==="
timeout 15 ros2 interface show software_msgs/msg/LocomotionStatus 2>&1 | head -80
