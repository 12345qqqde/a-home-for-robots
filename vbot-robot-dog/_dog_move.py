import json, math, time, urllib.request
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
DOG = 'http://127.0.0.1:8766'
SAFE, EMERG = 0.55, 0.32
NAMES = ['正前','左前','左','左后','正后','右后','右','右前']

def st():
    return json.loads(op.open(DOG + '/api/state', timeout=20).read())

def clr(d):
    cl = d.get('lidar') or []
    out = []
    for i in range(8):
        a0 = -math.pi/8 + i*math.pi/4; a1 = a0 + math.pi/4
        ds = [p[3] for p in cl if -0.15 <= p[2] <= 0.6 and a0 <= math.atan2(p[1], p[0]) < a1]
        out.append(min(ds) if ds else None)
    return out

def goal(direction, dist):
    return {"source":"robot_dog","input_type":"DagPresetRef",
            "input":{"relative_path":"atom/move_param.json","template_args":[
              {"name":"task_id","value_json":json.dumps(f"mv_{int(time.time()*1000)}")},
              {"name":"base_action_task","value_json":json.dumps(f"base_action.{direction.upper()}")},
              {"name":"distance_m","value_json":json.dumps(dist)},
              {"name":"tts","value_json":json.dumps("confirm")}]}}

def act(g):
    r = urllib.request.Request(DOG+'/api/action', data=json.dumps({'goal':g}).encode(),
        method='POST', headers={'Content-Type':'application/json'})
    return json.loads(op.open(r, timeout=120).read())

def turn(angle):
    return {"source":"robot_dog","input_type":"DagPresetRef",
            "input":{"relative_path":"atom/rotate_param.json","template_args":[
              {"name":"task_id","value_json":json.dumps(f"tn_{int(time.time()*1000)}")},
              {"name":"angle_rad","value_json":json.dumps(angle)},
              {"name":"tts","value_json":json.dumps("confirm")}]}}

def show(tag, d):
    p = d.get('pose') or {}; c = clr(d)
    s = ' | '.join(f'{NAMES[i]}:' + (f'{c[i]:.2f}' if c[i] is not None else '盲') for i in range(8))
    print(f'  {tag} 位置=({p.get("x",0):+.3f},{p.get("y",0):+.3f}) yaw={p.get("yaw",0):+.2f}')
    print(f'      净空 {s}')

d0 = st(); show('初始', d0)
c = clr(d0)
steps = []
if c[0] is not None and c[0] < SAFE:
    print(f'\n[安全] 正前 {c[0]:.2f}m < {SAFE}m → 先后退 0.3m 退开')
    r = act(goal('back', 0.3)); steps.append(('back 0.3', r))
    print(f'   执行 ok={r.get("ok")} status={r.get("status")} {str(r.get("message") or "")[:80]}')
    time.sleep(2)
    d1 = st(); show('后退后', d1)
    c = clr(d1)

if c[0] is not None and c[0] >= SAFE:
    print(f'\n[执行] 正前 {c[0]:.2f}m ≥ {SAFE}m → 前进 0.5m')
    r = act(goal('forward', 0.5)); steps.append(('forward 0.5', r))
    print(f'   执行 ok={r.get("ok")} status={r.get("status")} {str(r.get("message") or "")[:80]}')
    time.sleep(2)
    d2 = st(); show('前进后', d2)
else:
    print('\n[安全] 前方仍不足 → 原地转向 0.6rad 换方向')
    r = act(turn(0.6)); steps.append(('turn 0.6', r))
    print(f'   执行 ok={r.get("ok")} status={r.get("status")}')
    time.sleep(2)
    d2 = st(); show('转向后', d2)

print('\n=== 结果 ===')
for name, r in steps:
    print(f'  {name}: ok={r.get("ok")} status={r.get("status")}')
