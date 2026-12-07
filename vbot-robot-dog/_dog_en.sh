#!/bin/bash
source /tmp/dog_env.sh
for req in '{"enable":true}' '{"enabled":true}' '{"control_enable":true}' \
           '{"value":true}' '{"flag":true}' '{"open":true}' '{"on":true}'; do
  r=$(timeout 15 aorta service call /locomotion/control_enable "$req" 2>&1)
  st=$(echo "$r" | grep -oP 'status:/s*/K/S+' | head -1)
  msg=$(echo "$r" | grep -oP 'message:/s*"/K[^"]+' | head -1)
  echo "  $req → $st | $msg"
done
echo "=== 启用后再查状态 ==="
timeout 12 aorta topic echo /locomotion/status --count 1 2>&1 | grep -E "posture|current_action|motion"
