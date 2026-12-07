#!/bin/bash
# 探测狗上各传感器话题是否真的在发
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

for t in /lidar_points /lidar_packets /odometry /imu_raw /slam/status \
         /locomotion/status /lowlevel/servo_status /image_left_raw/h265_quarter; do
  out=$(timeout 6 aorta topic bw "$t" 2>&1 | tr '\n' ' ')
  printf '%-34s %s\n' "$t" "$out"
done
