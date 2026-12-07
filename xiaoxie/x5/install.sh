#!/bin/sh
# 安装/更新 X5 上的三个服务并设为开机自启.
# 用法:  sudo ./install.sh <电脑的IP>     例: sudo ./install.sh 192.168.1.100
set -e
PC_IP="${1:-127.0.0.1}"
APP_DIR="$(cd "$(dirname "$0")" && pwd)"
U=/etc/systemd/system

echo "应用目录: $APP_DIR"
echo "电脑地址: $PC_IP  (语音合成中转 tts_relay.py 所在机器)"

# 40 针 I2S1 声卡 (没接音频模块也无害)
modprobe snd-soc-simple-card 2>/dev/null || true

for n in x5-eyes x5-tts x5-body; do
  sed -e "s|@APP_DIR@|$APP_DIR|g" -e "s|@PC_IP@|$PC_IP|g" \
      "$APP_DIR/systemd/$n.service" > "$U/$n.service"
done
systemctl daemon-reload
systemctl enable x5-eyes x5-tts x5-body >/dev/null 2>&1 || true
systemctl restart x5-eyes x5-tts x5-body
sleep 6
echo "== 状态"
systemctl is-enabled x5-eyes x5-tts x5-body
systemctl is-active  x5-eyes x5-tts x5-body
echo
echo "日志:  journalctl -b -u x5-eyes -f"
