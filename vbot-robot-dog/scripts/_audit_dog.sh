#!/usr/bin/env bash
source /tmp/dog_env.sh 2>/dev/null
echo "=== aorta service --help ==="
aorta service --help 2>&1 | head -20
echo "=== aorta action --help ==="
aorta action --help 2>&1 | head -20
echo "=== voice/event 5s passive ==="
timeout 12 aorta topic echo /voice/event 2>&1 | head -40
echo "=== speak help ==="
aorta action send --help 2>&1 | head -25
