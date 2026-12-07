#!/bin/bash
source /tmp/dog_env.sh
echo "=== 调 /get_jpeg_images（左目 640x480）==="
timeout 30 aorta service call /get_jpeg_images '{"request":[{"channel_id":0,"width":640,"height":480,"quality":85,"undistort":false}]}' > /tmp/jpg_out.txt 2>&1
echo "exit=$?  大小=$(wc -c < /tmp/jpg_out.txt)"
head -25 /tmp/jpg_out.txt
echo "--- 尾部 ---"
tail -8 /tmp/jpg_out.txt
