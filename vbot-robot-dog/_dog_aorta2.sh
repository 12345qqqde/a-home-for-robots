#!/bin/bash
A=/opt/vita/aorta/bin/aorta
echo "=== 活跃主题 ==="; timeout 20 $A topic list 2>&1 | head -30
echo "=== 活跃服务 ==="; timeout 20 $A service list 2>&1 | head -25
