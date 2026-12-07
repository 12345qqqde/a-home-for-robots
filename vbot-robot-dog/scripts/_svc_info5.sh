#!/bin/bash
find /opt/vita/aorta/ros -name "*.srv" -o -name "*.msg" 2>/dev/null | grep -iE "periph|emotion|avatar|display" | head -20
echo "=== root of srv ==="
find /opt/vita/aorta/ros -maxdepth 2 -name "share" -type d 2>/dev/null | head