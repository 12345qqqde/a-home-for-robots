#!/usr/bin/env bash
echo "=== asr_result struct ==="
sed -n '1,60p' /opt/vita/aorta/ros/aorta_msgs/include/aorta_msgs/aorta_msgs/msg/detail/asr_result__struct.h
echo "=== AsrResult.idl ==="
find /opt/vita/aorta/ros/aorta_msgs -name "AsrResult.idl" 2>/dev/null | head -2
cat $(find /opt/vita/aorta/ros/aorta_msgs -name "AsrResult.idl" 2>/dev/null | head -1) 2>/dev/null | head -50
