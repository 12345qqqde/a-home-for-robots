#!/bin/bash
echo "=== top cpu ==="
ps aux --sort=-%cpu 2>/dev/null | head -12
echo "=== threads/limits ==="
cat /proc/sys/kernel/threads-max 2>/dev/null
ulimit -u
echo "=== collector? ==="
pgrep -af 'dog_collector' | head -5
echo "=== task count ==="
ps -eLf 2>/dev/null | wc -l