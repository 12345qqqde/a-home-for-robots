"""robot_vision 感知栈。

分层约定：
- core/   纯算法，不依赖 ROS，可离线测试
- nodes/  ROS 2 薄封装，只做消息转换和调度
- sim/    无硬件时的合成数据与整链路回放
"""
