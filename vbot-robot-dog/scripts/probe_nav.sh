#!/bin/bash
# 探测狗自带导航栈：NAVIGATE_TO 能不能直接吃目标坐标
source /tmp/dog_env.sh
A=/opt/vita/aorta/bin/aorta

try() {
  echo "===== $1 ====="
  echo "$2" > /tmp/_nav.json
  OUT=$($A action send --non-blocking --json @/tmp/_nav.json /rcp/execute_task 2>&1)
  echo "$OUT" | grep -E "goal-id|goal-secret|Error|error" | head -4
  GID=$(echo "$OUT" | grep -oP '(?<=--goal-id )[0-9a-fA-F-]+' | head -1)
  SEC=$(echo "$OUT" | grep -oP '(?<=--goal-secret )[0-9a-fA-F]+' | head -1)
  if [ -n "$GID" ]; then
    $A action wait --goal-id "$GID" --goal-secret "$SEC" --timeout 12 2>&1 | grep -E "Status|error|message|duration" | head -8
  fi
}

mk() {
  python3 - "$@" <<'PY'
import json,sys
rel=sys.argv[1]; pairs=sys.argv[2:]
ta=[]
for p in pairs:
    k,v=p.split("=",1)
    try: v=json.loads(v)
    except Exception: pass
    ta.append({"name":k,"value_json":json.dumps(v)})
print(json.dumps({"source":"robot_dog","input_type":"DagPresetRef",
  "input":{"relative_path":rel,"template_args":ta}},ensure_ascii=False))
PY
}

try "NAVIGATE_TO via move_param" "$(mk atom/move_param.json task_id=nav1 base_action_task=base_action.NAVIGATE_TO x=-1.0 y=0.0 distance_m=0.5 tts=none)"
try "navigate_param.json" "$(mk atom/navigate_param.json task_id=nav2 x=-1.0 y=0.0 tts=none)"
try "nav_param.json" "$(mk atom/nav_param.json task_id=nav3 x=-1.0 y=0.0 tts=none)"
try "DagSpec navigate arm" '{"source":"robot_dog","input_type":1,"input":{"task_id":"nav4","nodes":[{"id":"n1","command_type":10,"command_navigate":{"x":-1.0,"y":0.0}}]}}'
echo "===== pose after ====="
timeout 6 $A topic echo /odometry --count 1 2>/dev/null | grep -A4 pose_position | head -6