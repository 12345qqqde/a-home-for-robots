#!/bin/bash
# 狗侧体检：资源 / 网络 / 现有服务 / 落盘目录
echo "=== uptime/load ==="
uptime
echo "=== mem(MB) ==="
free -m | head -2
echo "=== threads ==="
echo "threads=$(ps -eL 2>/dev/null | wc -l) limit=$(ulimit -u)"
echo "=== top cpu ==="
ps -eo pcpu,pid,comm --sort=-pcpu | head -8
echo "=== internet to LLM gateway ==="
# 密钥不入仓（审计#3）：需先 export OPENDEV_KEY（或 ~/.dog_dev_key 存在）
if [ -z "$OPENDEV_KEY" ]; then
  [ -f "$HOME/.dog_dev_key" ] && OPENDEV_KEY=$(tr -d '[:space:]' < "$HOME/.dog_dev_key")
fi
if [ -z "$OPENDEV_KEY" ]; then echo "gw SKIP: no OPENDEV_KEY"; else
timeout 12 curl -s -o /dev/null -w "gw_http=%{http_code} t=%{time_total}\n" \
  -H "Authorization: Bearer $OPENDEV_KEY" \
  https://api.openai-next.com/v1/models 2>&1 || echo "gw FAIL rc=$?"
fi
echo "=== python ==="
python3 -c "import sys;print(sys.version.split()[0])"
python3 -c "import numpy;print('numpy',numpy.__version__)" 2>&1 | tail -1
python3 -c "import PIL;print('PIL',PIL.__version__)" 2>&1 | tail -1
echo "=== dirs ==="
mkdir -p /home/vbot/robot_dog && echo "home ok: $(ls -d /home/vbot/robot_dog)"
df -h /home/vbot | tail -1
echo "=== running collectors ==="
ps -eo pid,comm,args | grep -E "dog_collector|dog_node|dog_patrol|dog_voice" | grep -v grep | head
echo "=== aorta streams left ==="
echo "aorta_echo=$(pgrep -fc 'aorta topic echo' 2>/dev/null || echo 0)"
echo "=== systemd user ==="
systemctl --user is-system-running 2>&1 | head -1
loginctl show-user vbot -p Linger 2>&1 | head -1
