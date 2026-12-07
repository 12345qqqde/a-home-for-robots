#!/bin/bash
# 干净重启：按 pid 精确杀，确认端口释放后再起
D=/userdata/vbot/robot_dog
echo "--- before ---"
pgrep -af 'dog_node.py' | head

for p in $(pgrep -f 'dog_node.py'); do
  kill -9 "$p" 2>/dev/null
done
sleep 2
pkill -9 -f 'aorta topic echo' 2>/dev/null
sleep 2

echo "--- after kill ---"
pgrep -af 'dog_node.py' | head
echo "port8766_listening=$(ss -ltn 2>/dev/null | grep -c ':8766')"

cd "$D"
. "$D/env.sh"
setsid nohup python3 "$D/dog_node.py" </dev/null >>"$D/node.log" 2>&1 &
disown 2>/dev/null
sleep 12

echo "--- new pid ---"
pgrep -af 'dog_node.py' | head
echo "--- log ---"
tail -8 "$D/node.log"
echo "--- health ---"
timeout 10 curl -s http://127.0.0.1:8766/api/health | python3 -c "
import json,sys
h=json.load(sys.stdin)
print('pid',h['pid'],'uptime',h['uptime_s'],'children',h['children'],'threads',h['system_threads'])
for k,v in h['streams'].items():
    print('  %-11s msgs=%-6s age=%-7s alive=%-5s restarts=%s'%(k,v['msgs'],v['age_s'],v['alive'],v['restarts']))
print('errors',h['errors'])
"
