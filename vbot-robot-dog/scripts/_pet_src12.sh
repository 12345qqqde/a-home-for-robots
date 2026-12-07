#!/bin/bash
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
LOG=/userdata/vbot/robot_dog/node.log

echo "===== 1) SAFE_LAYDOWN 前后各 6 行上下文（最后一次）====="
grep -an 'SAFE_LAYDOWN' $LOG | tail -3 | cut -d: -f1 | while read n; do
  echo "---- around line $n ----"
  sed -n "$((n-6)),$((n+2))p" $LOG
done

echo
echo "===== 2) node.log 里所有可能的触发原因关键字统计 ====="
grep -acE 'low.?batt|battery|idle|timeout|no operator|watchdog|危险|跌落|tilt|pitch' $LOG 2>/dev/null

echo
echo "===== 3) 今天 00:00 之后 node.log 行数 / 最后 15 行 ====="
wc -l $LOG
tail -15 $LOG

echo
echo "===== 4) 进程与运行时长 ====="
ps -eo pid,etime,pcpu,cmd | grep -E 'dog_node|dog_voice|dog_push|dog_mic' | grep -v grep
