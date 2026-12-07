#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta

echo "===== 1) /system/sm_status 观察 30s（状态迁移）====="
timeout 30 $A topic echo /system/sm_status 2>&1 | grep -E 'state_name|state_id|in_power_saving|event|reason' | head -40

echo
echo "===== 2) edu_surface.json 里搜 touch/pet/laydown ====="
grep -iE 'touch|pet|laydown|down|摸' /opt/vita/aorta/edu/edu_surface.json 2>/dev/null | head -20
echo "--- edu_directory.json"
grep -iE 'touch|pet|laydown' /opt/vita/aorta/edu/edu_directory.json 2>/dev/null | head -20

echo
echo "===== 3) /app_param 下与 sm / touch 相关的配置 ====="
sudo find /app_param -maxdepth 3 -iname '*sm*' -o -maxdepth 3 -iname '*touch*' 2>/dev/null | head -20
ls /app_param 2>/dev/null | head -20

echo
echo "===== 4) 查 sm 节点进程 ====="
ps -eo pid,args | grep -iE '/sm|sm_node|state_machine' | grep -v grep | head -10

echo
echo "===== 5) node.log 里 SAFE_LAYDOWN 全历史（说明周期）====="
grep -c 'SAFE_LAYDOWN' /userdata/vbot/robot_dog/node.log
grep 'SAFE_LAYDOWN' /userdata/vbot/robot_dog/node.log | tail -6
