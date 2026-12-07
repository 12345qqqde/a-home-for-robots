#!/bin/bash
pkill -f dog_collector 2>/dev/null
sleep 1
cd /tmp
setsid nohup python3 /tmp/dog_collector.py > /tmp/collector.log 2>&1 < /dev/null &
sleep 14
echo "--- 进程数 ---"; pgrep -fc dog_collector
echo "--- 日志 ---"; tail -5 /tmp/collector.log
