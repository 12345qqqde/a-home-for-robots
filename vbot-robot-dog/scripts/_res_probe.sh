#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
echo "=== C++ SDK 头文件/库 ==="
ls /opt/vita/aorta/include/ 2>/dev/null | head -10
find /opt/vita/aorta -maxdepth 3 -name "*.h" -o -maxdepth 3 -name "*.hpp" 2>/dev/null | head -8
find /opt/vita/aorta -maxdepth 3 -name "libaorta*" 2>/dev/null | head -5
echo "=== python3 包的搜索路径里有无 aorta ==="
python3 -c "import sys; print([p for p in sys.path if 'aorta' in p or 'vita' in p])"
find /opt/vita -maxdepth 4 -name "aorta" -type d 2>/dev/null | head -5
echo "=== 不同分辨率 JPEG 帧大小 ==="
for wh in "320 240 50" "480 360 65" "640 480 60"; do
  set -- $wh
  python3 - <<PY
import subprocess,re
W,H,Q=$1,$2,$3
REQ='{"request":[{"channel_id":0,"width":%d,"height":%d,"quality":%d,"undistort":false},{"channel_id":1,"width":%d,"height":%d,"quality":%d,"undistort":false}]}'%(W,H,Q,W,H,Q)
p=subprocess.run(["/opt/vita/aorta/bin/aorta","service","call","/get_jpeg_images",REQ],capture_output=True,timeout=20)
m=re.findall(rb"data:\s*\[(.*?)\]",p.stdout,re.S)
sizes=[len([x for x in mm.split(b",") if x.strip()]) for mm in m]
print("%dx%d Q%d → 左%.0fKB 右%.0fKB 双通道%.0fKB/帧"%($1,$2,$3,sizes[0]/1024 if sizes else 0,sizes[1]/1024 if len(sizes)>1 else 0,sum(sizes)/1024))
PY
done
