#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
echo "=== H265 每帧字节数 / 带宽 ==="
python3 - <<'PY'
import subprocess,re,time
p=subprocess.Popen(["/opt/vita/aorta/bin/aorta","topic","echo","/image_left_raw/h265"],
                   stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
sizes=[];t0=time.time();buf=b""
while time.time()-t0<5:
    line=p.stdout.readline()
    if not line: break
    buf+=line
    if b"]" in buf and b"data:" in buf:
        # count numbers in the data block
        m=re.search(rb"data:\s*\[(.*?)\]",buf,re.S)
        if m:
            n=len([x for x in m.group(1).split(b",") if x.strip()])
            sizes.append(n); buf=b""
p.kill()
if sizes:
    el=5.0
    print("帧数 %d, 平均 %.0f B/帧, 约 %.0f KB/s, 峰值 %.0f B"%(len(sizes),sum(sizes)/len(sizes),sum(sizes)/el/1024,max(sizes)))
PY
echo "=== 低分辨率 JPEG 测试(320x240 Q55) ==="
python3 - <<'PY'
import subprocess,re,time
REQ='{"request":[{"channel_id":0,"width":320,"height":240,"quality":55,"undistort":false},{"channel_id":1,"width":320,"height":240,"quality":55,"undistort":false}]}'
sizes=[]
t0=time.time()
for i in range(8):
    p=subprocess.run(["/opt/vita/aorta/bin/aorta","service","call","/get_jpeg_images",REQ],capture_output=True,timeout=15)
    m=re.findall(rb"data:\s*\[(.*?)\]",p.stdout,re.S)
    if m: sizes.append(len([x for x in m[0].split(b",") if x.strip()]))
el=time.time()-t0
if sizes:
    print("8次耗时 %.2fs → %.1f fps, 平均 %.0f B/帧(L), 约 %.0f KB/s 双通道"%(el,8/el,sum(sizes)/len(sizes),sum(sizes)/el*2/1024))
PY
