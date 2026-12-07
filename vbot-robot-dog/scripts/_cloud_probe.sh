#!/bin/bash
echo "=== cloud_agent cwd/config ==="
ls -la /proc/5972/cwd 2>/dev/null
CWD=$(readlink /proc/5972/cwd 2>/dev/null)
echo "cwd=$CWD"
ls "$CWD"/config/ 2>/dev/null | head
echo "=== speech_service 进程(精确) ==="
ps -eo pid,args 2>/dev/null | grep -iE 'speech_service_aorta|speech_service_exec|unified_speech|speech_node' | grep -v grep | head
echo "=== 最近语音/云日志 ==="
find /userdata -iname "*.log" -newermt "2026-12-07 00:00" 2>/dev/null | grep -iE 'speech|cloud|voice|tts|audio' | head -6
echo "=== cloud_agent 日志尾 ==="
find "$CWD" /userdata -iname "*cloud*log*" 2>/dev/null | head -3
