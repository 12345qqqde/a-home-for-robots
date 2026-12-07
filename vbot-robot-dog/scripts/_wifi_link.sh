#!/bin/bash
echo "=== WiFi 链路速率/信号 ==="
cat /proc/net/wireless 2>/dev/null
iwdev=$(ls /sys/class/net | grep -E '^wl' | head -1)
echo "无线接口: $iwdev"
for f in /sys/class/net/$iwdev/statistics/tx_bytes /sys/class/net/$iwdev/statistics/rx_bytes; do
  echo "$f = $(cat $f 2>/dev/null)"
done
iw dev $iwdev link 2>/dev/null | head -12
iwconfig $iwdev 2>/dev/null | head -8
nmcli -f IN-USE,SSID,SIGNAL,RATE dev wifi 2>/dev/null | head -5
