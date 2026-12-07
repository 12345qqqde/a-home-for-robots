#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
echo "=== 1) 设备上有没有 actions 资源目录 ==="
for d in /opt/vita /userdata /opt; do
  find "$d" -maxdepth 6 -type d -name 'actions' 2>/dev/null | head -10
done
echo "=== 2) SHAKEHAND / HIGH_FIVE / LICK_HAND 文件 ==="
find / -xdev \( -iname '*SHAKEHAND*' -o -iname '*HIGH_FIVE*' -o -iname '*LICK_HAND*' -o -iname 'WAVE_50hz*' \) 2>/dev/null | head -30
echo "=== 3) npz 动作库总览 ==="
find / -xdev -name '*_50hz.npz' 2>/dev/null | head -40
echo "=== 4) rcp 预设 json ==="
find / -xdev -path '*actions/*.json' 2>/dev/null | head -20
echo "=== 5) atlas/资源包 ==="
find / -xdev -iname '*atlas*' -o -xdev -iname '*resource*pack*' 2>/dev/null | head -20
