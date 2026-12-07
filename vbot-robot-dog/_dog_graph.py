import rclpy, time
rclpy.init()
n = rclpy.create_node('graphcheck')
time.sleep(3)
names = n.get_topic_names_and_types()
print(f'我的节点直接看到 {len(names)} 个主题')
for t, ty in sorted(names)[:15]:
    print('  ', t, ty[0] if ty else '')
print('--- 发布者/订阅者 ---')
for t in ['/odometry', '/lidar_points', '/image_left_raw/h265']:
    try:
        info = n.get_publishers_info_by_topic(t)
        print(f'  {t}: {len(info)} 个发布者', [(i.node_name, i.qos_profile.reliability) for i in info][:2])
    except Exception as e:
        print(f'  {t}: {type(e).__name__}')
rclpy.shutdown()
