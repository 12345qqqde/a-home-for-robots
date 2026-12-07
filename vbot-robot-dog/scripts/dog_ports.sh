#!/bin/bash
echo "=== 8080 owner ==="
ss -ltnp 2>/dev/null | grep ':8080' || echo "(ss no perm for pid)"
pgrep -af 'http.server|SimpleHTTP' | head
echo "=== all listening ==="
ss -ltn 2>/dev/null | awk 'NR>1{print $4}' | sort -u | head -30
echo "=== firewall ==="
iptables -L -n 2>&1 | head -5
echo "=== node alive ==="
pgrep -af dog_node.py | head
echo "=== node health ==="
timeout 8 curl -s http://127.0.0.1:8766/api/health | python3 -c "
import json,sys
h=json.load(sys.stdin)
print('uptime',h['uptime_s'],'children',h['children'],'threads',h['system_threads'],'errors',h['errors'])
" 2>/dev/null || echo "health fail"
echo "=== load ==="
uptime
ps -eL 2>/dev/null | wc -l
