"""相机驱动：D435 与 USB 彩色相机。

D435 输出三路：彩色、左右红外、对齐后的深度。
USB 彩色相机只出图像，用于人脸。

参数 `use_sim` 为 true 时不打开硬件，直接发布合成场景，
用于没有相机时把整条链路先跑起来。
"""
from __future__ import annotations

import sys
import time
from typing import Optional

import numpy as np

from .base_node import VisionNode, rclpy

if rclpy is not None:
    from sensor_msgs.msg import CameraInfo, Image
    from std_msgs.msg import Header

try:
    import pyrealsense2 as rs  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - 无相机环境
    rs = None


class CameraDriver(VisionNode):
    def __init__(self) -> None:
        super().__init__("camera_driver")

        self.use_sim = bool(self.param("use_sim", False))
        self.color_width = int(self.param("color_width", 640))
        self.color_height = int(self.param("color_height", 480))
        self.fps = int(self.param("color_fps", 30))
        self.lock_exposure = bool(self.param("lock_exposure", True))

        self.pub_color = self.create_publisher(Image, "/camera/color", 10)
        self.pub_depth = self.create_publisher(Image, "/camera/aligned_depth", 10)
        self.pub_infra1 = self.create_publisher(Image, "/camera/infra1", 10)
        self.pub_infra2 = self.create_publisher(Image, "/camera/infra2", 10)
        self.pub_info = self.create_publisher(CameraInfo, "/camera/camera_info", 10)

        self.pipeline = None
        self._sim_state = None

        if self.use_sim or rs is None:
            if not self.use_sim:
                self.get_logger().warning("未检测到 pyrealsense2，回退到合成数据")
            self.use_sim = True
            from ..sim.synthetic import make_scene

            self._sim_scene = make_scene(seed=7)
            self.get_logger().info("相机驱动运行在合成数据模式")
        else:
            self._open_device()

        period = 1.0 / max(self.fps, 1)
        self.timer = self.create_timer(period, self._tick)

    def _open_device(self) -> None:
        """打开 D435 并锁定曝光，避免环境光变化导致颜色漂移。"""
        self.pipeline = rs.pipeline()
        config = rs.config()
        config.enable_stream(rs.stream.color, self.color_width, self.color_height, rs.format.bgr8, self.fps)
        config.enable_stream(rs.stream.depth, self.color_width, self.color_height, rs.format.z16, self.fps)
        config.enable_stream(rs.stream.infrared, 1, self.color_width, self.color_height, rs.format.y8, self.fps)
        config.enable_stream(rs.stream.infrared, 2, self.color_width, self.color_height, rs.format.y8, self.fps)

        profile = self.pipeline.start(config)
        device = profile.get_device()
        if self.lock_exposure:
            for sensor in device.query_sensors():
                if sensor.supports(rs.option.exposure):
                    sensor.set_option(rs.option.exposure, float(self.param("exposure_us", 8000)))
                    sensor.set_option(rs.option.gain, float(self.param("gain", 64.0)))
                    break

        depth_sensor = profile.get_device().first_depth_sensor()
        self.depth_scale = depth_sensor.get_depth_scale()
        self.get_logger().info(f"D435 已连接，depth_scale={self.depth_scale}")

    def _tick(self) -> None:
        if self.use_sim:
            self._publish_sim()
        else:
            self._publish_device()

    def _publish_sim(self) -> None:
        scene = self._sim_scene
        stamp = Header()
        stamp.stamp = self.get_clock().now().to_msg()
        stamp.frame_id = "camera_color_optical_frame"

        color = self.encode_image(scene.color, "bgr8")
        color.header = stamp
        self.pub_color.publish(color)

        depth_m = np.nan_to_num(scene.depth, nan=0.0).astype(np.float32)
        depth_img = self.encode_image(depth_m, "32FC1")
        depth_img.header = stamp
        self.pub_depth.publish(depth_img)

        for pub, arr in ((self.pub_infra1, scene.depth), (self.pub_infra2, scene.depth_learned)):
            ir = np.nan_to_num(arr, nan=0.0).astype(np.float32)
            ir = np.clip(ir / max(float(np.nanmax(arr)) if np.isfinite(arr).any() else 1.0, 1e-6) * 255.0, 0, 255).astype(
                np.uint8
            )
            msg = self.encode_image(ir, "mono8")
            msg.header = stamp
            pub.publish(msg)

        info = CameraInfo()
        info.header = stamp
        fx, fy, cx, cy = scene.intrinsics
        self.fill_camera_info(info, int(scene.color.shape[1]), int(scene.color.shape[0]), fx, fy, cx, cy)
        self.pub_info.publish(info)

    def _publish_device(self) -> None:
        frames = self.pipeline.wait_for_frames()
        color_frame = frames.get_color_frame()
        depth_frame = frames.get_depth_frame()
        ir1 = frames.get_infrared_frame(1)
        ir2 = frames.get_infrared_frame(2)
        if not color_frame or not depth_frame:
            return

        color = np.asanyarray(color_frame.get_data())
        depth_m = np.asanyarray(depth_frame.get_data()).astype(np.float32) * self.depth_scale

        stamp = Header()
        stamp.stamp = self.get_clock().now().to_msg()
        stamp.frame_id = "camera_color_optical_frame"

        msg = self.encode_image(color, "bgr8")
        msg.header = stamp
        self.pub_color.publish(msg)

        dmsg = self.encode_image(depth_m, "32FC1")
        dmsg.header = stamp
        self.pub_depth.publish(dmsg)

        for pub, frame in ((self.pub_infra1, ir1), (self.pub_infra2, ir2)):
            if frame is None:
                continue
            arr = np.asanyarray(frame.get_data())
            m = self.encode_image(arr, "mono8")
            m.header = stamp
            pub.publish(m)


class UsbCameraDriver(VisionNode):
    """USB 彩色相机，只负责人脸。用 OpenCV 的 V4L2 后端。"""

    def __init__(self) -> None:
        super().__init__("usb_cam_driver")
        import cv2  # 局部导入：没有 cv2 时这个节点不可用，但不影响其他节点

        self.cv2 = cv2
        index = int(self.param("device_index", 0))
        width = int(self.param("face_width", 1280))
        height = int(self.param("face_height", 720))
        fps = int(self.param("face_fps", 30))

        self.cap = cv2.VideoCapture(index, cv2.CAP_V4L2)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self.cap.set(cv2.CAP_PROP_FPS, fps)

        self.pub = self.create_publisher(Image, "/face/image_raw", 10)
        self.timer = self.create_timer(1.0 / max(fps, 1), self._tick)

    def _tick(self) -> None:
        ok, frame = self.cap.read()
        if not ok:
            self.get_logger().warning("USB 相机读帧失败", throttle_duration_sec=2.0)
            return
        msg = self.encode_image(frame, "bgr8")
        msg.header.frame_id = "face_optical_frame"
        self.pub.publish(msg)


def main(args: Optional[list] = None) -> None:
    if rclpy is None:
        print("未安装 rclpy，无法启动 ROS 2 节点", file=sys.stderr)
        return 1
    rclpy.init(args=args)
    node = CameraDriver()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
    return 0


def main_usb(args: Optional[list] = None) -> None:
    if rclpy is None:
        print("未安装 rclpy，无法启动 ROS 2 节点", file=sys.stderr)
        return 1
    rclpy.init(args=args)
    node = UsbCameraDriver()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
    return 0
