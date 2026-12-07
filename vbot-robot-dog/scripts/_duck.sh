#!/bin/bash
echo "===== duck_announcer.py 位置与内容 ====="
ls -l /proc/1935545/cwd 2>/dev/null
find / -name "duck_announcer.py" -not -path "*/proc/*" 2>/dev/null | head -5
echo
echo "===== 内容前 80 行 ====="
f=$(find / -name "duck_announcer.py" -not -path "*/proc/*" 2>/dev/null | head -1)
[ -n "$f" ] && sed -n '1,80p' "$f"
echo
echo "===== 是否含 pet/down/touch 关键字 ====="
[ -n "$f" ] && grep -nE "pet|down|touch|emotion|play_emotion|躺" "$f" | head -20
