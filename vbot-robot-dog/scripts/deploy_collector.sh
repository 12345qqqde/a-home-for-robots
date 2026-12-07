#!/bin/bash
# 重启狗上的 collector（带 /api/brief 瘦身端点）
pkill -f dog_collector.py 2>/dev/null
sleep 1
if [ ! -f /tmp/dog_env.sh ]; then
  cat > /tmp/dog_env.sh <<'EOF'
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:/opt/vita/aorta/ros/bin:$PATH
EOF
fi
source /tmp/dog_env.sh
cd /tmp
setsid nohup python3 /tmp/dog_collector.py </dev/null >>/tmp/dog_collector.log 2>&1 &
disown
sleep 6
echo "=== procs ==="
pgrep -af dog_collector.py
echo "=== threads ==="
ps -eL | wc -l
echo "=== brief size/time ==="
curl -s -o /tmp/_b.json -w "http=%{http_code} bytes=%{size_download} time=%{time_total}\n" \
  http://127.0.0.1:8766/api/brief
head -c 240 /tmp/_b.json
echo
echo "=== state size/time ==="
curl -s -o /dev/null -w "http=%{http_code} bytes=%{size_download} time=%{time_total}\n" \
  http://127.0.0.1:8766/api/state
echo "=== log tail ==="
tail -6 /tmp/dog_collector.log
