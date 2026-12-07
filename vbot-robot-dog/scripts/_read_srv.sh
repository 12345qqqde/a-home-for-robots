#!/bin/bash
echo "===== RuntimeControl.srv"
cat /opt/vita/aorta/ros/aorta_msgs/share/aorta_msgs/srv/RuntimeControl.srv
echo
echo "===== 找 power saving 相关 srv"
grep -rli "powersaving\|power_saving" /opt/vita/aorta/ros/*/share/*/srv/ 2>/dev/null | head -10
echo
echo "===== SetPowerSaving.srv"
cat /opt/vita/aorta/ros/software_msgs/share/software_msgs/srv/SetPowerSaving.srv 2>/dev/null
echo
echo "===== 找 ControlEnable"
grep -rli "ControlEnable" /opt/vita/aorta/ros/*/share/*/srv/ 2>/dev/null | head -5
echo
echo "===== 找 SetRunMode"
grep -rli "SetRunMode" /opt/vita/aorta/ros/*/share/*/srv/ 2>/dev/null | head -5
