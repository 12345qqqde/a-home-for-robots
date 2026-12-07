#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
echo "=== aorta python SDK ==="
python3 -c "import aorta; print('SDK_OK'); print([x for x in dir(aorta) if not x.startswith('_')][:25])" 2>&1 | head -4
echo "=== 单次 get_jpeg_images 耗时 ==="
python3 - <<'PY'
import subprocess,time
t0=time.time()
for i in range(5):
    p=subprocess.run(["/opt/vita/aorta/bin/aorta","service","call","/get_jpeg_images",'{"req_id":"x","pre_check":false}'],capture_output=True,timeout=15)
print("5次平均 %.3fs/帧 → %.1ffps" % ((time.time()-t0)/5, 5/(time.time()-t0)))
PY
echo "=== 图像相关话题 ==="
/opt/vita/aorta/bin/aorta topic list 2>/dev/null | grep -iE 'image|jpeg|camera|stereo' | head -12
