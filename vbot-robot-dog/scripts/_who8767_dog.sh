#!/bin/bash
# 在狗上盯 50 秒，看谁连 dog_voice(8767)
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
echo "start $(date +%H:%M:%S)"
for i in $(seq 1 50); do
  L=$(ss -tn 2>/dev/null | grep -E ':8767' | grep -v LISTEN)
  if [ -n "$L" ]; then echo "[$(date +%H:%M:%S)] $L"; fi
  sleep 1
done
echo "done $(date +%H:%M:%S)"
