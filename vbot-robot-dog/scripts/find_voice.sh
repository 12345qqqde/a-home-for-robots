#!/bin/bash
# 找出与"语音对话/唤醒词/ASR/TTS"相关的服务与进程
export PATH=/opt/vita/aorta/bin:$PATH
echo "=== systemd units (system) ==="
systemctl list-units --all --no-pager 2>/dev/null | grep -iE "voice|dialog|asr|tts|wake|audio|vui|chat|llm|gpt|vln|xiao|dati" | head -40
echo
echo "=== systemd units (user) ==="
systemctl --user list-units --all --no-pager 2>/dev/null | grep -iE "voice|dialog|asr|tts|wake|audio|vui|chat|llm|gpt|vln" | head -20
echo
echo "=== processes ==="
ps -eo pid,user,pcpu,etime,args --sort=-pcpu 2>/dev/null | grep -viE "grep|ps -eo" | grep -iE "voice|dialog|asr|tts|wake|audio|vui|chat|llm|gpt|vln|xiao|dati|whisper|sherpa|funasr|porcupine|openwake" | head -30
echo
echo "=== all exec procs (top 25 by cpu) ==="
ps -eo pid,user,pcpu,args --sort=-pcpu 2>/dev/null | head -25
echo
echo "=== unit files matching ==="
ls /etc/systemd/system/ 2>/dev/null | grep -iE "voice|dialog|asr|tts|wake|audio|vui|chat|llm|vln" | head -20
ls /lib/systemd/system/ 2>/dev/null | grep -iE "voice|dialog|asr|tts|wake|audio|vui|chat|llm|vln" | head -20
echo
echo "=== sudo check ==="
sudo -n true 2>&1 | head -2
