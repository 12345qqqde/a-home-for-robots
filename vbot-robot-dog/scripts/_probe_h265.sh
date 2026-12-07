#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH

echo "=== 各 h265 话题带宽/频率 ==="
for t in /image_left_raw/h265 /image_right_raw/h265 /image_left_raw/h265_half /image_right_raw/h265_half /image_left_raw/h265_quarter /image_right_raw/h265_quarter; do
  echo "--- $t ---"
  timeout 8 aorta topic bw "$t" 2>&1 | head -6
done

echo
echo "=== echo 默认输出是否原始二进制 ==="
timeout 10 aorta topic echo -c 3 /image_left_raw/h265_half > /tmp/echo_noRaw.bin 2>/dev/null
echo "noRaw 字节数: $(stat -c%s /tmp/echo_noRaw.bin)"
echo "前 16 字节(eval 写法):"
head -c 16 /tmp/echo_noRaw.bin | od -An -tx1

echo
echo "=== echo --raw 输出大小 ==="
timeout 10 aorta topic echo --raw -c 3 /image_left_raw/h265_half > /tmp/echo_raw.txt 2>/dev/null
echo "raw 字节数: $(stat -c%s /tmp/echo_raw.txt)"
head -c 120 /tmp/echo_raw.txt
