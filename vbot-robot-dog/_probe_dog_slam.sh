for f in /tmp/slam_map_run.sh /tmp/slam_svc.sh /tmp/slam_modes.sh /tmp/slam_call.sh; do
  echo "===== $f"
  head -25 "$f" 2>&1
done
