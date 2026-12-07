#!/bin/bash
# 把 S600 的 WiFi 切到指定热点。
# 用脚本文件执行，避免 shell 变量传递时的中文编码问题。

SSID='把梦偷走的Pura 90 Pro'
PASS='12345678'
LOG=/tmp/wifi_switch.log

exec >"$LOG" 2>&1
echo "=== $(date) 开始切换 ==="
echo "目标 SSID: $SSID"

# 1. 扫描确认热点存在
nmcli device wifi rescan >/dev/null 2>&1
sleep 6
echo "--- 扫描结果 ---"
nmcli -f SSID,SIGNAL device wifi list | grep -i "Pura" || echo "未扫到"

# 2. 删除旧的热点连接（避免冲突）
nmcli connection delete "$SSID" >/dev/null 2>&1

# 3. 新建连接配置并激活
#    wifi.ssid 用 UTF-8 直接写，nmcli 能正确处理
nmcli connection add \
    type wifi \
    con-name "$SSID" \
    ifname wlan0 \
    ssid "$SSID" \
    wifi-sec.key-mgmt wpa-psk \
    wifi-sec.psk "$PASS" 2>&1 | tail -3

echo "--- 激活 ---"
nmcli connection up "$SSID" 2>&1 | tail -3

# 4. 等 DHCP 拿地址
sleep 8
echo "--- 结果 ---"
ip -4 addr show wlan0 | grep inet
nmcli device status | grep wifi
echo "=== $(date) 完成 ==="
