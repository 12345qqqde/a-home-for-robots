#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
# 抬头朝前上方，让镜头对准站着的人
timeout 12 aorta service call /locomotion/head_action '{"target_state":1,"mode":0,"req_id":"look1","pre_check":false,"target_angles":[0.55,0.0],"duration_ms":1500}' 2>&1 | tail -2
sleep 2
curl -s -m 6 http://127.0.0.1:8766/api/left.jpg -o /tmp/_now.jpg
ls -l /tmp/_now.jpg
