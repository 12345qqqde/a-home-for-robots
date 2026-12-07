#!/bin/bash
# 4-model concurrency: does the 4-core BPU actually run 4 streams in parallel?
cd /tmp
echo "=== 4 concurrent YOLOv5x instances, each pinned to its own core ==="
pids=""
for c in 1 2 3 4; do
  timeout 200 hrt_model_exec perf \
    --model_file /opt/hobot/model/s600/basic/yolov5x_672x672_nv12.hbm \
    --model_name yolov5x_672x672_nv12 --core_id $c --frame_count 400 \
    > /tmp/par_$c.log 2>&1 &
  pids="$pids $!"
done
wait $pids

total=0
for c in 1 2 3 4; do
  lat=$(grep 'Average    latency' /tmp/par_$c.log | sed 's/.*is: //' | tr -d '\r')
  fps=$(grep 'Frame      rate' /tmp/par_$c.log | sed 's/.*is: //' | tr -d '\r')
  printf '  core%d  lat=%-12s fps=%s\n' "$c" "${lat:-FAIL}" "${fps:-}"
  v=$(echo "$fps" | sed 's/ FPS//')
  total=$(echo "$total + $v" | bc 2>/dev/null || echo "$total")
done
echo "  --- aggregate: $total FPS (vs 122 single) ---"
