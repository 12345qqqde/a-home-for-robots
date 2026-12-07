#!/bin/bash
# restart_collector.sh —— 干净重启 collector，并量测线程数与响应时间
pkill -9 -f dog_collector.py 2>/dev/null
pkill -9 -f 'aorta topic ec[h]o' 2>/dev/null
sleep 1
echo "--- threads before start ---"
ps -eL 2>/dev/null | wc -l
echo "--- procs ---"
ps -e 2>/dev/null | wc -l

cd /tmp
setsid nohup python3 /tmp/dog_collector.py </dev/null >>/tmp/dog_collector.log 2>&1 &
disown
sleep 8

echo "--- pid ---"
pgrep -af dog_collector.py | head -2
echo "--- threads after ---"
ps -eL 2>/dev/null | wc -l

echo "--- /api/state ---"
curl -s -m 12 -o /tmp/_s.json -w 'state_bytes=%{size_download} t=%{time_total}s http=%{http_code}\n' http://127.0.0.1:8766/api/state
head -c 260 /tmp/_s.json; echo
echo "--- /api/left.jpg ---"
curl -s -m 12 -o /tmp/_c.jpg -w 'cam_bytes=%{size_download} t=%{time_total}s http=%{http_code}\n' http://127.0.0.1:8766/api/left.jpg
echo "--- /api/map ---"
curl -s -m 12 -o /tmp/_m.png -w 'map_bytes=%{size_download} t=%{time_total}s http=%{http_code}\n' http://127.0.0.1:8766/api/map
echo "--- log tail ---"
tail -4 /tmp/dog_collector.log
echo "=== DONE ==="
