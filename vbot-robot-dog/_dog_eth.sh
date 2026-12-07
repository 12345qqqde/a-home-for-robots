#!/bin/bash
echo "=== 网卡 ==="
ip -4 addr show | grep -E "^[0-9]+:|inet " | head -12
for EP in 192.168.127.10 127.0.0.1; do
cat > /tmp/c_$EP.json5 <<JSON
{ mode: "client", connect: { endpoints: ["tcp/$EP:7448"] },
  scouting: { multicast: { enabled: false } },
  transport: { unicast: { qos: { enabled: false } } } }
JSON
echo "=== 连 $EP:7448 ==="
ZENOH_SESSION_CONFIG_URI=/tmp/c_$EP.json5 timeout 18 /opt/vita/aorta/bin/aorta topic list 2>&1 | tail -4
done
