#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
echo "=== services matching voice/agent/chat ==="
aorta service list 2>&1 | grep -iE "voice|agent|chat|awake|wake|dialog|interact|asr|tts|speech|audio" | head -40
echo
echo "=== topics matching ==="
aorta topic list 2>&1 | grep -iE "voice|agent|chat|awake|wake|dialog|asr|tts|speech|audio|mic" | head -40
echo
echo "=== writable configs in /userdata owned by vbot ==="
ls -la /userdata 2>/dev/null | head -20
find /userdata -maxdepth 3 -iname "*cloud_agent*" -o -maxdepth 3 -iname "*wake*" 2>/dev/null | head -10
echo
echo "=== 可从 vbot 读到的 cloud agent 相关文件 ==="
for p in /userdata /etc/vita /opt/vita/aorta/edu /app_param; do
  ls -ld $p 2>/dev/null
done
echo
echo "=== vbot 能否写 /userdata ==="
touch /userdata/_vbot_write_test 2>&1 && echo "WRITABLE" && rm -f /userdata/_vbot_write_test
