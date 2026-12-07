#!/usr/bin/env bash
echo "--- say ---"
curl -s -m 20 -X POST http://127.0.0.1:8767/api/chat -H 'Content-Type: application/json' -d '{"text":"说 你好，我是机器狗，对话层已经接通"}'
echo
echo "--- status ---"
curl -s -m 20 -X POST http://127.0.0.1:8767/api/chat -H 'Content-Type: application/json' -d '{"text":"状态"}'
echo
