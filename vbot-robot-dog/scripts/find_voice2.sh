#!/bin/bash
echo "=== units in vita slices ==="
systemctl list-units --all --no-pager 2>/dev/null | grep -iE "vita|speech|voice|agent|interaction|decision" | head -40
echo
echo "=== unit list all (names only, sorted) ==="
systemctl list-unit-files --no-pager --type=service 2>/dev/null | awk '{print $1}' | sort | head -80
echo
echo "=== /app dirs ==="
ls /app 2>/dev/null | head -40
echo
echo "=== procs with agent/speech/wake ==="
ps -eo pid,user,pcpu,args --sort=-pcpu 2>/dev/null | grep -iE "agent|speech|wake|voice|llm|chat|dialog|vita" | grep -v grep | head -30
echo
echo "=== user's own voice scripts ==="
ls -la /tmp/*.py 2>/dev/null | head -30
echo
echo "=== dog_voice.py head ==="
head -60 /tmp/dog_voice.py 2>/dev/null
