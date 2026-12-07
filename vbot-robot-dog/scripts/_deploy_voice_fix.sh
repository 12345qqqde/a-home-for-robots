#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
pkill -f 'dog_voice.py' 2>/dev/null
sleep 1
sed -i 's/\r$//' /tmp/dog_voice.py
setsid nohup python3 /tmp/dog_voice.py 8767 >/tmp/dog_voice.log 2>&1 < /dev/null &
sleep 4
echo "=== voice 进程 ==="
pgrep -af 'dog_voice.py 8767' | head -2
echo "=== health ==="
curl -s -m 5 http://127.0.0.1:8767/api/health
echo
echo "=== 站起测试(新逻辑) ==="
curl -s -m 20 -X POST http://127.0.0.1:8767/api/act -H 'Content-Type: application/json' -d '{"action":"stand"}'
echo
