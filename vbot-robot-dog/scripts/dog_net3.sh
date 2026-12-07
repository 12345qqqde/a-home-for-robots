#!/bin/bash
echo "=== links ==="
ip -o link show | awk '{print $2, $9}'
echo "=== routes ==="
ip route
echo "=== who am i talking to ==="
echo "SSH_CONNECTION=$SSH_CONNECTION"
echo "SSH_CLIENT=$SSH_CLIENT"
echo "=== netns ==="
ls /var/run/netns 2>/dev/null || echo "(none)"
echo "=== all addr incl down ==="
ip -o addr show | awk '{print $2, $3, $4}'
echo "=== 8766 bind ==="
ss -ltnp 2>/dev/null | grep 8766
