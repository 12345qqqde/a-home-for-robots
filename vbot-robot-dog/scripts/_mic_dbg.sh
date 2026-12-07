#!/usr/bin/env bash
source /tmp/dog_env.sh 2>/dev/null
echo "=== env test ==="
python3 - <<'EOF'
import subprocess, time
p = subprocess.Popen(["/opt/vita/aorta/bin/aorta","topic","echo","/raw_audio_dump"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
t0=time.time(); n=0
while time.time()-t0 < 3:
    line = p.stdout.readline()
    if not line: break
    n += 1
    if n <= 12: print(repr(line[:80]))
print("lines in 3s:", n)
p.terminate()
EOF
echo "=== proc env ==="
pid=$(pgrep -f "dog_mic_stream.py 8768" | head -1)
echo "pid=$pid"
tr '\0' '\n' < /proc/$pid/environ 2>/dev/null | grep -E "ZENOH|RMW|ROS_DOMAIN" | head -5
