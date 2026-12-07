#!/bin/bash
# 干净基线：停掉所有占相机/网络的自家进程
pkill -f "dog_stream.py" 2>/dev/null
sleep 1
echo "=== 已停自家采集进程 ==="
pgrep -af "dog_stream" | head -2 || echo "无残留"
echo "=== 干净状态下 JPEG 服务延迟(3次) ==="
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
REQ='{"request":[{"channel_id":0,"width":640,"height":480,"quality":80,"undistort":false},{"channel_id":1,"width":640,"height":480,"quality":80,"undistort":false}]}'
python3 - <<PY
import subprocess,time,re
REQ='''$REQ'''
ts=[]
for i in range(6):
    t0=time.time()
    p=subprocess.run(["/opt/vita/aorta/bin/aorta","service","call","/get_jpeg_images",REQ],capture_output=True,timeout=20)
    ts.append(time.time()-t0)
print("每次 %.3fs → 干净延迟可跑 %.1f fps"%(sum(ts)/len(ts), 1/(sum(ts)/len(ts))))
PY
