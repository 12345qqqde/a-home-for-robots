#!/bin/bash
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
echo "===== A) /tmp/dog_voice.py 里与摸头/头伺服相关的全部行 ====="
grep -nE 'pet|摸|head_servo|headservo|err|touch' /tmp/dog_voice.py | head -40

echo
echo "===== B) 狗上所有 py 文件里含 pet_loop 的 ====="
grep -rln 'pet_loop' /tmp /userdata 2>/dev/null | head

echo
echo "===== C) 今天 07:00 后 dog_voice 是否还在被调用（看 LOG 长度与最后时间）====="
python3 - <<'PY'
import urllib.request, json
try:
    d=json.loads(urllib.request.urlopen('http://127.0.0.1:8767/api/log',timeout=6).read().decode())
    print('log entries:', len(d))
    for e in d[-4:]:
        print(' ', e.get('t'), e.get('role'), e.get('text'))
except Exception as e:
    print('ERR', e)
PY

echo
echo "===== D) 头部伺服实时 12 秒采样（看 yaw_err 是否常超 0.2）====="
python3 - <<'PY'
import urllib.request, json, time
for i in range(8):
    try:
        d=json.loads(urllib.request.urlopen('http://127.0.0.1:8767/api/headservo',timeout=6).read().decode())
        print('%2d pitch_err=%.3f yaw_err=%.3f pitch_t=%.3f yaw_t=%.3f'%(i,d['pitch_err'],d['yaw_err'],d['pitch_target'],d['yaw_target']))
    except Exception as e:
        print(i,'ERR',e)
    time.sleep(1.5)
PY
