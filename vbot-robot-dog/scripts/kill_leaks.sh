#!/bin/bash
echo "=== leaked aorta procs before ==="; pgrep -cf 'aorta topic ec[h]o'
pkill -9 -f 'aorta topic ec[h]o'
sleep 2
echo "=== after kill ==="; pgrep -cf 'aorta topic ec[h]o'
echo "threads: $(ps -eL --no-headers 2>/dev/null | wc -l)  procs: $(ps -e --no-headers 2>/dev/null | wc -l)"
uptime