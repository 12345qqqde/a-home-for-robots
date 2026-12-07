#!/bin/bash
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
echo "===== 1) 全盘搜「再摸摸」的 py 文件 ====="
grep -rl '再摸摸' / --include='*.py' 2>/dev/null | head -10

echo
echo "===== 2) 全盘搜 pyc 里含「再摸摸」的 ====="
for f in $(find /userdata /tmp /opt/vita/edu /app -name '*.pyc' 2>/dev/null | head -300); do
  if grep -qa '再摸摸' "$f" 2>/dev/null; then echo "HIT $f"; fi
done

echo
echo "===== 3) 谁最近调过 dog_voice 的 /api/chat（看 python 进程 + 网络）====="
ss -tn 2>/dev/null | grep -E ':8767' | head -10

echo
echo "===== 4) 当前姿态 ====="
timeout 6 /opt/vita/aorta/bin/aorta topic echo --count 1 /locomotion/status 2>&1 | grep -E 'posture|motion|current_action' | head -6
