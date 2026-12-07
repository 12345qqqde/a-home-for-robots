#!/bin/bash
echo "=== USB设备(找音频) ==="
lsusb 2>/dev/null | head -12
echo "=== usb音频播放服务配置 ==="
find / -name "usb_audio_playback_service.yaml" 2>/dev/null | head -2
cat $(find / -name "usb_audio_playback_service.yaml" 2>/dev/null | head -1) 2>/dev/null | head -30
echo "=== 音频服务进程cwd ==="
ls -la /proc/6062/cwd 2>/dev/null
echo "=== USB音频相关内核日志 ==="
dmesg 2>/dev/null | grep -iE 'usb.*audio|snd|sound|audio' | tail -8
echo "=== /dev/snd 全部 ==="
ls -la /dev/snd/ 2>/dev/null
