#!/bin/bash
echo "=== 找 speech_service 进程 ==="
ps -eo pid,args 2>/dev/null | grep -iE 'speech_service|speech_ser' | grep -v grep | head -5
echo "=== 全部进程名(非内核) ==="
ps -eo comm 2>/dev/null | sort -u | grep -ivE '^\[' | head -60
echo "=== speech 配置/可执行 ==="
find / -iname "*speech_service*" 2>/dev/null | grep -vE '/proc/|/sys/' | head -8
