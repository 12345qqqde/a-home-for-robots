#!/bin/bash
# 部署 6 路并发采集版 dog_stream（30fps）
pkill -f "dog_stream.py" 2>/dev/null; sleep 1
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
nohup python3 /tmp/dog_stream.py 8769 > /tmp/dog_stream.log 2>&1 &
sleep 4
echo "=== 进程 ==="; pgrep -af "dog_stream.py" | head -2
echo "=== health ==="; curl -s -m 5 http://127.0.0.1:8769/api/health
echo ""
echo "=== 3秒帧数(本机loopback) ==="
python3 - <<'PY'
import urllib.request,time
r=urllib.request.urlopen("http://127.0.0.1:8769/api/left.mjpg",timeout=8)
buf=b'';fr=0;t0=time.time()
while time.time()-t0<3.0:
    c=r.read(4096)
    if not c:break
    buf+=c
    while b'--frame' in buf:
        i=buf.find(b'--frame');buf=buf[i+7:];fr+=1
print("loopback %.1f fps"%(fr/3.0))
PY