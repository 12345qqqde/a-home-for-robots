"""一键启动：先跑通链路，再逐个替换真实硬件。

用法：
    ros2 launch robot_vision robot_vision.launch.py use_sim:=true
    ros2 launch robot_vision robot_vision.launch.py use_sim:=false
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    # rclpy needs the `ros__parameters` layout, which `params.yaml` does not have.
    # That file stays the source of truth for core/; ros_params.yaml mirrors it for nodes.
    config = os.path.join(
        get_package_share_directory("robot_vision"), "config", "ros_params.yaml"
    )

    use_sim = LaunchConfiguration("use_sim")
    dry_run = LaunchConfiguration("dry_run")

    return LaunchDescription(
        [
            DeclareLaunchArgument("use_sim", default_value="true"),
            DeclareLaunchArgument("dry_run", default_value="true"),
            Node(
                package="robot_vision",
                executable="camera_driver",
                name="camera_driver",
                parameters=[config, {"use_sim": use_sim}],
                output="screen",
            ),
            Node(
                package="robot_vision",
                executable="depth_enhance",
                name="depth_enhance",
                parameters=[config],
                output="screen",
            ),
            Node(
                package="robot_vision",
                executable="block_detector",
                name="block_detector",
                parameters=[config],
                output="screen",
            ),
            Node(
                package="robot_vision",
                executable="block_pose",
                name="block_pose",
                parameters=[config],
                output="screen",
            ),
            Node(
                package="robot_vision",
                executable="usb_cam_driver",
                name="usb_cam_driver",
                parameters=[config],
                output="screen",
            ),
            Node(
                package="robot_vision",
                executable="face_detector",
                name="face_detector",
                parameters=[config],
                output="screen",
            ),
            Node(
                package="robot_vision",
                executable="face_recognizer",
                name="face_recognizer",
                parameters=[config],
                output="screen",
            ),
            Node(
                package="robot_vision",
                executable="liveness_checker",
                name="liveness_checker",
                parameters=[config],
                output="screen",
            ),
            Node(
                package="robot_vision",
                executable="auth_gate",
                name="auth_gate",
                parameters=[config],
                output="screen",
            ),
            Node(
                package="robot_vision",
                executable="mission_manager",
                name="mission_manager",
                parameters=[config],
                output="screen",
            ),
            Node(
                package="robot_vision",
                executable="grasp_planner",
                name="grasp_planner",
                parameters=[config],
                output="screen",
            ),
            Node(
                package="robot_vision",
                executable="arm_executor",
                name="arm_executor",
                parameters=[config, {"dry_run": dry_run}],
                output="screen",
            ),
            Node(
                package="robot_vision",
                executable="supervisor",
                name="supervisor",
                parameters=[config],
                output="screen",
            ),
        ]
    )
