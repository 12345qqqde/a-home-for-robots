"""消息与核心数据结构之间的转换。

把 ROS 消息的组装细节集中在这里，节点里只出现业务逻辑。
"""
from __future__ import annotations

from typing import Iterable, List, Optional, Sequence, Tuple

from robot_vision.core.types import AuthResult, BBox, Block


def block_from_msg(msg) -> Block:
    return Block(
        id=msg.id,
        class_id=int(msg.class_id),
        class_name=msg.class_name,
        bbox=BBox(float(msg.bbox[0]), float(msg.bbox[1]), float(msg.bbox[2]), float(msg.bbox[3])),
        confidence=float(msg.confidence),
        centroid=(msg.centroid.x, msg.centroid.y, msg.centroid.z),
        size=(msg.size.x, msg.size.y, msg.size.z),
        yaw=float(msg.yaw),
        graspable=bool(msg.graspable),
        visibility=float(msg.visibility),
        stamp=msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9,
    )


def fill_block_msg(msg, block: Block) -> None:
    msg.id = block.id
    msg.class_id = int(block.class_id)
    msg.class_name = block.class_name
    msg.bbox = [float(block.bbox.x1), float(block.bbox.y1), float(block.bbox.x2), float(block.bbox.y2)]
    msg.confidence = float(block.confidence)
    msg.centroid.x = float(block.centroid[0])
    msg.centroid.y = float(block.centroid[1])
    msg.centroid.z = float(block.centroid[2])
    msg.size.x = float(block.size[0])
    msg.size.y = float(block.size[1])
    msg.size.z = float(block.size[2])
    msg.yaw = float(block.yaw)
    msg.graspable = bool(block.graspable)
    msg.visibility = float(block.visibility)


def auth_from_msg(msg) -> AuthResult:
    return AuthResult(
        person_id=msg.person_id,
        authorized=bool(msg.authorized),
        liveness=bool(msg.liveness),
        liveness_score=float(msg.liveness_score),
        quality=float(msg.quality),
        confidence=float(msg.confidence),
        stamp=msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9,
    )


def fill_auth_msg(msg, auth: AuthResult) -> None:
    msg.person_id = auth.person_id
    msg.authorized = bool(auth.authorized)
    msg.liveness = bool(auth.liveness)
    msg.liveness_score = float(auth.liveness_score)
    msg.quality = float(auth.quality)
    msg.confidence = float(auth.confidence)
