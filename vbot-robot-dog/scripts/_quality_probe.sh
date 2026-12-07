#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
echo "=== quality 对体积的影响(480x270 固定) ==="
for Q in 20 30 40 50 60 80; do
python3 - <<PY
import subprocess,re
Q=$Q
REQ='{"request":[{"channel_id":0,"width":480,"height":270,"quality":%d,"undistort":false},{"channel_id":1,"width":480,"height":270,"quality":%d,"undistort":false}]}'%(Q,Q)
p=subprocess.run(["/opt/vita/aorta/bin/aorta","service","call","/get_jpeg_images",REQ],capture_output=True,timeout=20)
m=re.findall(rb"data:\s*\[(.*?)\]",p.stdout,re.S)
sizes=[len([x for x in mm.split(b",") if x.strip()]) for mm in m]
tot=sum(sizes)
print("Q%-3d 双通道 %6.1f KB/帧  → 129KB/s 隧道可跑 %.1f fps 单目"%(Q,tot/1024,129/(sizes[0]/1024) if sizes else 0))
PY
done
echo "=== --raw 膨胀率(H265 一帧) ==="
timeout 5 /opt/vita/aorta/bin/aorta topic echo --raw --count 1 /image_left_raw/h265 2>/dev/null | wc -c
