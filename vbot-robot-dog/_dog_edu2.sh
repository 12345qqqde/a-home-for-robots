#!/bin/bash
echo "=== edu_directory.json ==="
cat /opt/vita/aorta/edu/edu_directory.json 2>&1 | head -60
echo "=== aorta CLI 帮助 ==="
/opt/vita/aorta/bin/aorta --help 2>&1 | head -25
