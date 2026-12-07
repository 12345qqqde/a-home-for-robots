"""授权门控：识别分、活体分、质量分三者共同决定 authorized。

判定规则集中在这里，上游节点只负责产分数。
多帧投票避免单帧跳变导致的误放行。
"""
from __future__ import annotations

import numpy as np

from .base_node import VisionNode, rclpy

if rclpy is not None:
    from robot_vision_interfaces.msg import AuthResult, FaceArray
    from sensor_msgs.msg import Image

from ..core.face_gate import VoteTracker, quality_gate, select_primary_face


class AuthGate(VisionNode):
    def __init__(self) -> None:
        super().__init__("auth_gate")

        self.sim_threshold = float(self.param("similarity_threshold", 0.45))
        self.live_threshold = float(self.param("liveness_threshold", 0.50))
        self.window = int(self.param("vote_window", 5))
        self.agree = int(self.param("vote_agree", 3))

        self.votes = VoteTracker(window=self.window, agree=self.agree)
        self._latest_image = None
        self._last_auth: AuthResult | None = None

        self.create_subscription(Image, "/face/image_raw", self._on_image, 10)
        self.create_subscription(FaceArray, "/security/faces_auth", self._on_faces, 10)
        self.pub = self.create_publisher(AuthResult, "/security/auth", 10)

    def _on_image(self, msg) -> None:
        self._latest_image = np.frombuffer(msg.data, dtype=np.uint8).reshape(msg.height, msg.width, 3)

    def _on_faces(self, msg) -> None:
        faces = [(f.bbox[0], f.bbox[1], f.bbox[2], f.bbox[3]) for f in msg.faces]
        primary = select_primary_face(faces)

        out = AuthResult()
        out.header = msg.header

        if primary is None:
            self.votes.reset()
            out.person_id = "none"
            out.authorized = False
            out.liveness = False
            out.quality = 0.0
            out.confidence = 0.0
            self.pub.publish(out)
            return

        face = msg.faces[faces.index(primary)]

        quality = 0.0
        if self._latest_image is not None:
            report = quality_gate(self._latest_image, primary)
            quality = float(np.clip(report.sharpness / 200.0, 0.0, 1.0) * 0.5 + 0.5)
            if not report.ok:
                self.get_logger().info(f"质量门控拒绝: {report.reasons}", throttle_duration_sec=1.0)

        identified = face.similarity >= self.sim_threshold and face.person_id != "unknown"
        live = bool(face.liveness) and face.liveness_score >= self.live_threshold

        confidence = float(face.similarity * 0.6 + face.liveness_score * 0.3 + quality * 0.1)
        confirmed = self.votes.update(face.person_id if identified else "unknown")

        authorized = bool(identified and live and confirmed == face.person_id)
        if authorized and (self._last_auth is None or self._last_auth.person_id != face.person_id):
            self.get_logger().info(f"授权通过: {face.person_id}，置信度 {confidence:.3f}")

        out.person_id = face.person_id
        out.authorized = authorized
        out.liveness = live
        out.liveness_score = float(face.liveness_score)
        out.quality = float(quality)
        out.confidence = confidence

        self._last_auth = out
        self.pub.publish(out)


def main(args=None) -> None:
    if rclpy is None:
        raise SystemExit("未安装 rclpy")
    rclpy.init(args=args)
    node = AuthGate()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
