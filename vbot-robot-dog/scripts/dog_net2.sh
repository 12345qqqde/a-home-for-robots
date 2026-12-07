#!/bin/bash
echo "=== whoami/home ==="
whoami; echo "HOME=$HOME"; ls -ld "$HOME" 2>&1
echo "=== writable dirs ==="
for d in "$HOME" /tmp /var/tmp /userdata /opt/vita; do
  if [ -w "$d" ]; then echo "WRITABLE $d"; else echo "no       $d"; fi
done
echo "=== resolv ==="
cat /etc/resolv.conf 2>&1 | head -6
echo "=== route ==="
ip route 2>&1 | head -6
echo "=== dns tests ==="
for h in api.openai-next.com www.baidu.com; do
  timeout 6 getent hosts "$h" >/dev/null 2>&1 && echo "DNS OK $h" || echo "DNS FAIL $h"
done
echo "=== raw ip egress (no dns) ==="
timeout 8 curl -s -o /dev/null -w "baidu_ip http=%{http_code} t=%{time_total}\n" http://110.242.68.66/ 2>&1 || echo "baidu_ip FAIL rc=$?"
timeout 8 curl -s -o /dev/null -w "gw_dns223 http=%{http_code} t=%{time_total}\n" --dns-servers 223.5.5.5 https://api.openai-next.com/v1/models 2>&1 | tail -1 || true
echo "=== ping gw via 8.8.8.8 resolve ==="
timeout 8 curl -s -o /dev/null -w "gw_resolve http=%{http_code} t=%{time_total}\n" --resolve api.openai-next.com:443:104.21.0.0 https://api.openai-next.com/v1/models 2>&1 | tail -1 || true
echo "=== laptop reachable from dog? ==="
timeout 5 bash -c 'cat < /dev/null > /dev/tcp/192.168.43.4/8770' 2>/dev/null && echo "laptop8770 OPEN" || echo "laptop8770 closed"
