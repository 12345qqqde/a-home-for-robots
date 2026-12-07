#!/bin/bash
A=/opt/vita/aorta/bin/aorta
echo "=== topic 子命令 ==="; $A topic --help 2>&1 | head -18
echo "=== service 子命令 ==="; $A service --help 2>&1 | head -18
