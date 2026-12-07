#!/usr/bin/env bash
set -u
J() { printf '%s' "$1" > /tmp/_q.json; curl -s --max-time 25 -X POST -H 'Content-Type: application/json' --data-binary @/tmp/_q.json http://127.0.0.1:8767/api/chat; echo; }
echo "--- 1 状态 ---"; J '{"text":"状态"}'
echo "--- 2 说 ---"; J '{"text":"说 你好，我是机器狗，对话层已上线"}'
echo "--- 3 未知 ---"; J '{"text":"今天天气怎么样"}'
echo "--- 4 前进(应被姿态拦) ---"; J '{"text":"前进半米"}'
echo "--- log tail ---"; tail -6 /tmp/dog_voice.log
