#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
echo "=== JPEG 实际尺寸(验证 width/height 是否被忽略) ==="
python3 - <<'PY'
import subprocess,re,base64
REQ='{"request":[{"channel_id":0,"width":320,"height":240,"quality":50,"undistort":false},{"channel_id":1,"width":320,"height":240,"quality":50,"undistort":false}]}'
p=subprocess.run(["/opt/vita/aorta/bin/aorta","service","call","/get_jpeg_images",REQ],capture_output=True,timeout=20)
m=re.findall(rb"data:\s*\[(.*?)\]",p.stdout,re.S)
if m:
    nums=[int(x) for x in m[0].split(b",") if x.strip()]
    jpg=bytes(nums)
    print("L JPEG 头部:", jpg[:4].hex())
    # 解析 SOF0/SOF2 找宽高
    i=2
    while i < len(jpg)-9:
        if jpg[i]!=0xFF: i+=1; continue
        mk=jpg[i+1]
        if mk in (0xC0,0xC1,0xC2):
            h=(jpg[i+5]<<8)|jpg[i+6]; w=(jpg[i+7]<<8)|jpg[i+8]
            print("实际解码尺寸: %dx%d (请求 320x240)"%(w,h)); break
        if mk in (0xD8,0xD9,0x01) or 0xD0<=mk<=0xD7: i+=2
        else:
            ln=(jpg[i+2]<<8)|jpg[i+3]; i+=2+ln
PY
echo "=== aorta CLI 是否有 binary/raw 输出选项 ==="
/opt/vita/aorta/bin/aorta topic echo --help 2>&1 | head -20
