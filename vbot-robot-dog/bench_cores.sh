#!/bin/bash
# Multi-core scaling test on RDK S600 BPU (4 cores)
cd /tmp
echo "=== single-core vs 4-core throughput ==="
for m in yolov8n_640x640_nv12 yolov5x_672x672_nv12 deeplabv3plus_efficientnetb0_1024x2048_nv12; do
  f=/opt/hobot/model/s600/basic/$m.hbm
  [ -f "$f" ] || continue
  echo "--- $m ---"
  for core in 1 "1,2" "1,2,3,4"; do
    out=$(timeout 120 hrt_model_exec perf --model_file "$f" --model_name "$m" --core_id "$core" --frame_count 400 2>&1)
    lat=$(echo "$out" | grep 'Average    latency' | sed 's/.*is: //' | tr -d '\r')
    fps=$(echo "$out" | grep 'Frame      rate' | sed 's/.*is: //' | tr -d '\r')
    printf '  core_id=%-8s lat=%-12s fps=%s\n' "$core" "${lat:-FAIL}" "${fps:-}"
  done
done
