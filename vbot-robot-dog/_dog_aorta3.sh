#!/bin/bash
cat > /tmp/edu_client.json5 <<'JSON'
{
  mode: "client",
  connect: { endpoints: ["tcp/127.0.0.1:7448"] },
  scouting: { multicast: { enabled: false } },
  transport: { unicast: { qos: { enabled: false } } }
}
JSON
export ZENOH_SESSION_CONFIG_URI=/tmp/edu_client.json5
A=/opt/vita/aorta/bin/aorta
echo "=== 主题 ==="; timeout 25 $A topic list 2>&1 | tail -30
