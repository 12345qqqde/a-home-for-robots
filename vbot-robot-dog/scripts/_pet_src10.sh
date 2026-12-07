#!/bin/bash
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
AORTA=/opt/vita/aorta/bin/aorta

echo "===== 1) 最近 action_report（5 条）====="
timeout 10 $AORTA topic echo --count 5 /locomotion/action_report 2>&1 | tail -40

echo
echo "===== 2) node.log 里今天 07:0x 之后的 touch / pet / laydown 字样 ====="
grep -aiE 'touch|pet|摸|SAFE_LAYDOWN|laydown' /userdata/vbot/robot_dog/node.log 2>/dev/null | tail -20
echo "(-- 若上面为空表示无) --"

echo
echo "===== 3) 当前姿态 ====="
timeout 6 $AORTA topic echo --count 1 /locomotion/status 2>&1 | grep -aE 'posture|motion|current_action' | head -6

echo
echo "===== 4) 谁在连 8767（除 sshd 外）====="
ss -tn 2>/dev/null | grep 8767 | head -10
echo "(空=没人连)"

echo
echo "===== 5) 狗上还有哪些带 pet/brain 字样的文件 ====="
ls -la /tmp/*.py 2>/dev/null | head -20
