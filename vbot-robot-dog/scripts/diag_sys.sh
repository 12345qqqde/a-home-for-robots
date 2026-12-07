#!/bin/bash
echo "=== failed units ==="; systemctl list-units --state=failed --no-pager 2>/dev/null | head -10
echo "=== aorta/slam/lidar units ==="; systemctl list-units --no-pager 2>/dev/null | grep -iE 'aorta|slam|lidar|vita|rcp|robot' | head -15
echo "=== /app ==="; ls /app 2>/dev/null | head -20
echo "=== /opt/vita ==="; ls /opt/vita 2>/dev/null | head -10
echo "=== launch scripts ==="; ls /app/*.sh /opt/vita/*.sh /app/aorta/*.sh 2>/dev/null | head -10
echo "=== sudo test ==="; sudo -n true 2>&1 | head -2