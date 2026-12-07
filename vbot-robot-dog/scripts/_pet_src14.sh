#!/bin/bash
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
echo "===== A) duck_announcer.py 里有没有触发动作/说话的代码 ====="
grep -nE 'chat|act|lowlevel|play_emotion|set_speak|requests\.post|urllib' /userdata/vbot/robot_dog/duck_announcer.py 2>/dev/null | head -20
echo "(空=它只做日志播报)"

echo
echo "===== B) dog_node.py 里有没有摸头相关（再次确认带大小写/拼音） ====="
grep -niE 'pet|mo ?tou|touch|caress|stroke|stroke|pat\b' /userdata/vbot/robot_dog/dog_node.py 2>/dev/null | head -20
echo "(空=无)"

echo
echo "===== C) 现在到 30 秒后，姿态是否有变化（watch） ====="
for i in 1 2 3 4 5 6; do
  timeout 5 /opt/vita/aorta/bin/aorta topic echo --count 1 /locomotion/status 2>/dev/null | grep -aoE '"posture": *"[A-Z]+"|"motion": *"[A-Z]+"' | tr '\n' ' '
  echo " [t=$i]"
  sleep 4
done
