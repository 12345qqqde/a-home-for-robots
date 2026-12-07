#!/bin/bash
# 对比 dog_node 与 duck_announcer 的环境，找订阅差异
PID=$(pgrep -f 'dog_node.py' | head -1)
DPID=$(pgrep -f 'duck_announcer.py' | head -1)
echo "dog_node pid=$PID duck pid=$DPID"
for p in $PID $DPID; do
  echo "=== proc $p ($(cat /proc/$p/comm 2>/dev/null)) ==="
  tr '\0' '\n' < /proc/$p/environ 2>/dev/null | grep -E '^PYTHONPATH|^ROS_DOMAIN_ID|^RMW|^AMENT|^LD_LIBRARY' | head -6
done
echo "=== cmdline ==="
tr '\0' ' ' < /proc/$PID/cmdline 2>/dev/null; echo
tr '\0' ' ' < /proc/$DPID/cmdline 2>/dev/null; echo
