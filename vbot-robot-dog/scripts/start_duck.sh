#!/bin/bash
# 启动/重启 duck_announcer（选择性静音守护进程），幂等。
# 必须走 env.sh（带 ROS_LOCALHOST_ONLY=1 和完整 aorta 环境），
# 否则 rclpy 发现不了 /voice/event 的发布者。
pkill -f 'duck_announcer.py' 2>/dev/null
sleep 1
source /userdata/vbot/robot_dog/env.sh
cd /userdata/vbot/robot_dog
setsid nohup python3 duck_announcer.py >> duck.log 2>&1 < /dev/null &
sleep 2
if pgrep -f 'python3 duck_announcer.py' > /dev/null; then
  echo "DUCK_ALIVE pid=$(pgrep -f 'python3 duck_announcer.py' | head -1)"
else
  echo "DUCK_DEAD"
  tail -5 duck.log
fi
