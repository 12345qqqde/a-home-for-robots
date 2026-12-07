#!/bin/bash
# 部署并启动常驻流节点（狗侧）。幂等。
# 父进程用 ROS2(fastrtps) 做二进制订阅；aorta 子进程由代码内部强制 zenoh。
# 注意：不能用 set -u —— ROS2 的 setup.bash 引用未定义变量会直接终止脚本
D=/userdata/vbot/robot_dog
mkdir -p "$D" || exit 1

# 先温和后强杀，并确认端口真的空出来 —— 否则新进程 bind 失败、
# 老进程继续用几分钟前的雷达快照对外服务（这正是"点一直不消失"的元凶之一）
for i in 1 2 3; do
  pkill -f 'dog_node.py' 2>/dev/null
  pkill -f 'dog_collector.py' 2>/dev/null
  sleep 1
  pkill -9 -f 'dog_node.py' 2>/dev/null
  pkill -9 -f 'dog_collector.py' 2>/dev/null
  pkill -9 -f 'aorta topic echo' 2>/dev/null
  sleep 1
  if ! (exec 3<>/dev/tcp/127.0.0.1/8766) 2>/dev/null; then break; fi
  echo "port 8766 still busy, retry $i"
done
echo "=== remaining ==="
pgrep -af 'dog_node.py|dog_collector.py' | head -5
echo "(none above = clean)"

cat > "$D/env.sh" <<'EOF'
source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:/opt/vita/aorta/ros/bin:$PATH
export DOG_NODE_HOME=/userdata/vbot/robot_dog
export DOG_NODE_PORT=8766
export PYTHONUNBUFFERED=1
EOF

cd "$D"
. "$D/env.sh"
setsid nohup python3 "$D/dog_node.py" </dev/null >>"$D/node.log" 2>&1 &
disown 2>/dev/null
sleep 10

echo "=== pid ==="
pgrep -af 'python3 .*dog_node.py' | head -3
echo "=== log tail ==="
tail -12 "$D/node.log"
echo "=== health ==="
timeout 10 curl -s http://127.0.0.1:8766/api/health | python3 -c "
import json,sys
h=json.load(sys.stdin)
print('uptime',h['uptime_s'],'children',h['children'],'sys_threads',h['system_threads'])
for k,v in h['streams'].items():
    print('  %-11s msgs=%-6s restarts=%-3s age=%-7s alive=%-5s src=%s' % (
        k,v['msgs'],v['restarts'],v['age_s'],v['alive'],v.get('src','aorta')))
print('errors',h['errors'])
"
echo "=== brief ==="
timeout 10 curl -s -o /tmp/_b.json -w "http=%{http_code} bytes=%{size_download} t=%{time_total}\n" http://127.0.0.1:8766/api/brief
python3 -c "
import json
b=json.load(open('/tmp/_b.json'))
print('pose',b.get('pose'))
print('lidar_n',len(b.get('lidar') or []),'meta',b.get('lidar_meta'))
print('loco',b.get('locomotion'))
"
echo "=== resources ==="
echo "threads=$(ps -eL 2>/dev/null | wc -l) aorta_echo=$(pgrep -fc 'aorta topic echo' 2>/dev/null || echo 0)"
