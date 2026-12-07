#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在狗上订阅 /grid_map/compressed（foxglove_msgs/CompressedImage），
把 SLAM 栅格图解码落盘成 PNG，并写 meta json 供 /api/map 读取。"""
import json
import os
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from foxglove_msgs.msg import CompressedImage

OUT_PNG = "/tmp/grid_map.png"
OUT_META = "/tmp/grid_map.json"
TMP = "/tmp/grid_map.raw"


class Grab(Node):
    def __init__(self):
        super().__init__("grid_map_grab")
        qos = QoSProfile(depth=1,
                         reliability=ReliabilityPolicy.BEST_EFFORT,
                         history=HistoryPolicy.KEEP_LAST)
        self.sub = self.create_subscription(CompressedImage, "/grid_map/compressed",
                                            self.on_msg, qos)
        self.n = 0

    def on_msg(self, msg):
        data = bytes(msg.data)
        fmt = (msg.format or "").lower()
        with open(TMP, "wb") as f:
            f.write(data)
        # 判断是否为完整图片（JPEG/PNG 魔数）
        is_img = data[:2] == b"\xff\xd8" or data[:8] == b"\x89PNG\r\n\x1a\n"
        if is_img:
            ext = ".jpg" if data[:2] == b"\xff\xd8" else ".png"
            png = OUT_PNG if ext == ".png" else "/tmp/grid_map.jpg"
            with open(png, "wb") as f:
                f.write(data)
            if ext == ".jpg":
                try:
                    import subprocess
                    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", "/tmp/grid_map.jpg",
                                    OUT_PNG], timeout=10, check=False)
                except Exception:
                    pass
        else:
            # 非图片：可能有 header+raw，尝试 zlib 解
            try:
                import zlib
                raw = zlib.decompress(data)
                open(TMP + ".z", "wb").write(raw)
            except Exception:
                pass
        self.n += 1
        try:
            st = os.stat(OUT_PNG)
        except OSError:
            st = None
        meta = {
            "n": self.n,
            "format": msg.format,
            "bytes": len(data),
            "is_image": is_img,
            "frame_id": getattr(msg.header, "frame_id", ""),
            "stamp": {"sec": msg.header.stamp.sec, "nanosec": msg.header.stamp.nanosec},
            "png_bytes": st.st_size if st else 0,
            "png_mtime": st.st_mtime if st else 0,
            "ts": time.time(),
        }
        with open(OUT_META + ".tmp", "w") as f:
            json.dump(meta, f)
        os.replace(OUT_META + ".tmp", OUT_META)


def main():
    rclpy.init()
    node = Grab()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
