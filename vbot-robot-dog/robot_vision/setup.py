from setuptools import find_packages, setup

package_name = "robot_vision"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["tests"]),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        (
            "share/" + package_name + "/config",
            ["config/params.yaml", "config/ros_params.yaml"],
        ),
        ("share/" + package_name + "/launch", ["launch/robot_vision.launch.py"]),
    ],
    install_requires=["setuptools", "numpy", "opencv-python"],
    zip_safe=True,
    maintainer="robot_vision maintainers",
    maintainer_email="dev@example.com",
    description="Block grasping and person recognition perception stack",
    license="Apache-2.0",
    entry_points={
        "console_scripts": [
            "camera_driver = robot_vision.nodes.camera_driver:main",
            "usb_cam_driver = robot_vision.nodes.camera_driver:main_usb",
            "depth_enhance = robot_vision.nodes.depth_enhance:main",
            "block_detector = robot_vision.nodes.block_detector:main",
            "block_pose = robot_vision.nodes.block_pose:main",
            "face_detector = robot_vision.nodes.face_detector:main",
            "face_recognizer = robot_vision.nodes.face_recognizer:main",
            "liveness_checker = robot_vision.nodes.liveness_checker:main",
            "auth_gate = robot_vision.nodes.auth_gate:main",
            "mission_manager = robot_vision.nodes.mission_manager:main",
            "grasp_planner = robot_vision.nodes.grasp_planner:main",
            "arm_executor = robot_vision.nodes.arm_executor:main",
            "supervisor = robot_vision.nodes.supervisor:main",
        ],
    },
)
