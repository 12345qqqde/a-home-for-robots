import json, time, urllib.request
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
DOG = 'http://127.0.0.1:8766'

def state():
    return json.loads(op.open(DOG + '/api/state', timeout=15).read())

def posture(d):
    import re
    raw = (d.get('locomotion') or {}).get('raw', '')
    m = re.search(r'posture:/s*(/S+)', raw)
    return m.group(1) if m else '?'

d0 = state(); p0 = d0.get('pose') or {}
print(f'动作前  姿态={posture(d0)}  位姿 x={p0.get("x"):.3f} y={p0.get("y"):.3f}')

goal = {"source": "robot_dog", "input_type": "DagPresetRef",
        "input": {"relative_path": "atom/move_param.json",
                  "template_args": [
                      {"name": "task_id", "value_json": json.dumps("probe_move_1")},
                      {"name": "base_action_task", "value_json": json.dumps("base_action.MOVE_FORWARD")},
                      {"name": "distance_m", "value_json": json.dumps(0.3)},
                      {"name": "tts", "value_json": json.dumps("confirm")}]}}
r = urllib.request.Request(DOG + '/api/action', data=json.dumps({"goal": goal}).encode(),
                           method='POST', headers={'Content-Type': 'application/json'})
res = json.loads(op.open(r, timeout=90).read())
print('下发结果 ok=', res.get('ok'), 'status=', res.get('status'))
print('  wait:', (res.get('wait') or '')[:220].replace('\n', ' '))

time.sleep(2)
d1 = state(); p1 = d1.get('pose') or {}
print(f'动作后  姿态={posture(d1)}  位姿 x={p1.get("x"):.3f} y={p1.get("y"):.3f}')
import math
print(f'位移 {math.hypot(p1.get("x",0)-p0.get("x",0), p1.get("y",0)-p0.get("y",0)):.3f} m')
