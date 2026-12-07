#!/bin/bash
. /userdata/vbot/robot_dog/env.sh 2>/dev/null || . /tmp/dog_env.sh
echo "=== BMS 全字段 ==="
timeout 12 aorta topic echo /bms_state --count 1 2>/dev/null | grep -vE 'aorta_header|publish_stamp|publisher_node|sequence|^\s*}|^}|^{' | head -30
echo
echo "=== 直接发一个 0.2rad 转向，看 RCP 的完整拒绝理由 ==="
cat > /tmp/_t.json <<'JSON'
{"source":"robot_dog","input_type":"DagPresetRef","input":{"relative_path":"atom/rotate_param.json","template_args":[{"name":"task_id","value_json":"\"probe_turn\""},{"name":"angle_rad","value_json":"0.2"},{"name":"tts","value_json":"\"\""}]}}
JSON
timeout 25 aorta action send --non-blocking --json @/tmp/_t.json /rcp/execute_task 2>&1 | tail -6
echo "--- wait ---"
GID=$(timeout 25 aorta action send --non-blocking --json @/tmp/_t.json /rcp/execute_task 2>&1 | grep -oE '\-\-goal-id [0-9a-f-]+' | head -1 | cut -d' ' -f2)
GSEC=$(timeout 25 aorta action send --non-blocking --json @/tmp/_t.json /rcp/execute_task 2>&1 | grep -oE '\-\-goal-secret [0-9a-f]+' | head -1 | cut -d' ' -f2)
echo "gid=$GID"
echo
echo "=== locomotion 状态全文 ==="
timeout 12 aorta topic echo /locomotion/status --count 1 2>/dev/null | grep -vE 'aorta_header|publish_stamp|publisher_node|sequence' | head -25