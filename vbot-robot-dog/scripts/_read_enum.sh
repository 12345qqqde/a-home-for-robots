#!/bin/bash
echo "===== RuntimeControlCommand"
cat /opt/vita/aorta/ros/aorta_msgs/share/aorta_msgs/msg/RuntimeControlCommand.msg 2>/dev/null
echo
echo "===== RuntimeControlOutcome"
cat /opt/vita/aorta/ros/aorta_msgs/share/aorta_msgs/msg/RuntimeControlOutcome.msg 2>/dev/null
echo
echo "===== ServiceStatus"
cat /opt/vita/aorta/ros/aorta_msgs/share/aorta_msgs/msg/ServiceStatus.msg 2>/dev/null | head -20
echo
echo "===== 找 power_saving fbs"
find / -name "*power_saving*" 2>/dev/null | head -10
echo
echo "===== 找 schemas 目录"
ls -d /opt/vita/aorta/schemas /app/schemas /app_param/schemas 2>/dev/null
