#!/bin/bash
# 在狗上自测：趴下 → 看姿态 → 站起 → 看姿态
set -u
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH

q() { curl -s --max-time 30 -X POST -H 'Content-Type: application/json' -d "{\"text\":\"$1\"}" http://127.0.0.1:8767/api/chat; echo; }
posture() {
  curl -s --max-time 4 http://127.0.0.1:8766/api/state \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); l=d.get("locomotion") or {}; print("posture=",l.get("posture"),"motion=",l.get("motion"),"action=",l.get("current_action"))' 2>/dev/null
}
echo "== before"; posture
echo "== say 趴下"; q "你好小狗趴下"
sleep 4
echo "== after lie"; posture
echo "== say 站起"; q "你好小狗站起"
sleep 6
echo "== after stand"; posture
echo "== last log"; tail -8 /tmp/dog_voice.log
