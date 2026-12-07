#!/bin/bash
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

echo "===== 1) 狗上搜「摸头/好舒服/再摸摸/pet」脚本 ====="
grep -rniE '好舒服|再摸摸|摸头|pet_loop|PET_NEEDED|head_touch' \
  /userdata/vbot /tmp --include='*.py' --include='*.sh' 2>/dev/null | head -20

echo
echo "===== 2) crontab / systemd user units ====="
crontab -l 2>&1 | head -10
ls /etc/cron.d 2>/dev/null | head
systemctl list-units --type=service --state=running 2>/dev/null | grep -iE 'vita|vbot|dog|pet' | head -10

echo
echo "===== 3) 所有 python 进程完整命令行 ====="
ps -eo pid,etime,pcpu,args 2>/dev/null | grep python3 | grep -v grep | head -25

echo
echo "===== 4) /tmp 下最近修改的脚本 ====="
ls -lat /tmp/*.py /tmp/*.sh 2>/dev/null | head -15

echo
echo "===== 5) 谁在周期性发动作：连续 3 次采样 action_report 的 req_id 前缀 ====="
A=/opt/vita/aorta/bin/aorta
for i in 1 2 3; do
  timeout 6 $A topic echo --count 1 /locomotion/action_report 2>&1 | grep -E 'req_id|action_name|terminal_status' | tr '\n' ' '
  echo " <-- sample $i"
  sleep 1
done
