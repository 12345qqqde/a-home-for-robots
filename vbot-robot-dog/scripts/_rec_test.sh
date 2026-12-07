#!/bin/bash
# 测试麦克风录音链路：_rec.py 连 TCP 8768 录 N 秒 PCM → wav（不需要 aorta env）
echo "=== 录3秒 ==="
timeout 15 python3 /tmp/_rec.py 8768 3 /tmp/mic_test.wav 2>&1 | tail -4
echo "=== wav文件 ==="
ls -la /tmp/mic_test.wav 2>/dev/null
echo "=== mic服务 ==="
pgrep -af dog_mic_stream.py | head -1
