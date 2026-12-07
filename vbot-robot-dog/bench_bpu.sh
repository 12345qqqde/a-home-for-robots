#!/bin/bash
# Benchmark prebuilt BPU models on RDK S600, single BPU core
cd /tmp
for m in yolov8n_640x640_nv12 yolo11n_detect_nashp_640x640_nv12 yolo11n_pose_nashp_640x640_nv12 yolo11n_seg_nashp_640x640_nv12 yolov8n_seg_640x640_nv12 yolov5x_672x672_nv12 yolov3_darknet53_416x416_nv12 resnet50_224x224_nv12 mobilenetv2_224x224_nv12 deeplabv3plus_efficientnetb0_1024x2048_nv12 unet_mobilenet_1024x2048_nv12 centernet_resnet101_512x512_nv12 fastscnn_efficientnetb0_1024x2048_nv12 ssd_mobilenetv1_300x300_nv12; do
  f=/opt/hobot/model/s600/basic/$m.hbm
  [ -f "$f" ] || { printf '%-45s %s\n' "$m" "MISSING"; continue; }

  # try graph names in order: file basename, then main_graph
  lat=""; fps=""
  for cand in "$m" main_graph; do
    out=$(timeout 120 hrt_model_exec perf --model_file "$f" --model_name "$cand" --core_id 1 --frame_count 200 2>&1)
    l=$(echo "$out" | grep 'Average    latency' | sed 's/.*is: //' | tr -d '\r')
    if [ -n "$l" ]; then
      lat="$l"
      fps=$(echo "$out" | grep 'Frame      rate' | sed 's/.*is: //' | tr -d '\r')
      break
    fi
  done
  printf '%-45s %-14s %s\n' "$m" "${lat:-FAIL}" "${fps:-}"
done
