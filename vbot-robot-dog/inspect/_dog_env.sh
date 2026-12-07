source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:/opt/vita/aorta/ros/bin:$PATH
export DOG_NODE_HOME=/userdata/vbot/robot_dog
export DOG_NODE_PORT=8766
export PYTHONUNBUFFERED=1
