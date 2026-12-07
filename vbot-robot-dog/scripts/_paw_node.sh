#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
echo "=== dog_node.py 里的抬爪/握手关键词 ==="
grep -n -i -e 'paw' -e 'shake' -e 'hand' -e 'leg' -e 'policy' -e 'lowlevel_action' -e 'action_path' /userdata/vbot/robot_dog/dog_node.py | head -50
echo "=== 文件规模 ==="
wc -l /userdata/vbot/robot_dog/dog_node.py
echo "=== 同目录还有什么 ==="
ls -la /userdata/vbot/robot_dog/ | head -30
echo "=== RL_ACTION_POLICY 相关调用 ==="
grep -rn 'RL_ACTION_POLICY\|HIMLOCO_ACTION\|action_params_json' /userdata/vbot/ 2>/dev/null | head -20
