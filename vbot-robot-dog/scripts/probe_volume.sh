#!/bin/bash
# probe_volume.sh —— 探测 /volume_control 的合法 app_name
export ROS_DOMAIN_ID=178
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/aorta_msgs/share/aorta_msgs/local_setup.bash 2>/dev/null
source /opt/vita/aorta/ros/speech_msgs/share/speech_msgs/local_setup.bash 2>/dev/null

# 先读当前默认音量：app_name 空串
for app in "" "machine_language" "machineLanguage" "tts" "chat" "chat_tts" "system" "safety" "voice" "aorta" "audio" "media" "music" "alarm" "notification" "prompt" "default"; do
  echo "--- app_name='$app' ---"
  timeout 6 ros2 service call /volume_control speech_msgs/srv/VolumeControl \
    "{app_name: '$app', volume: 50}" 2>&1 | grep -v 'waiting\|Permanently' | head -4
done
