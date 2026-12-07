"""推理服务协议：机械狗和 S600 共用的报文格式。

设计目标「简单 + 够快」：
  * 固定 16 字节头，body 长度可算，避免粘包
  * 图像用 JPEG（体积小，两端 cv2 直接编解码）
  * 结果用 JSON（可读、字段好扩展）

报文格式：
    magic   4 字节  b"RVI1"
    kind    4 字节  uint32  报文类型
    length  4 字节  uint32  body 长度
    seq     4 字节  uint32  序号，回包原样带回
    body    length 字节
"""
from __future__ import annotations

import json
import socket
import struct
from typing import Any, Dict, Tuple

MAGIC = b"RVI1"
HEADER_FMT = ">4sIII"                      # magic, kind, length, seq
HEADER_SIZE = struct.calcsize(HEADER_FMT)  # 16

# ---- 报文类型 ----
KIND_PING = 1
KIND_PONG = 2
KIND_DETECT = 3           # 请求人体检测，body = JPEG
KIND_DETECT_RESULT = 4    # body = JSON
KIND_DEPTH = 5            # 请求避障分析，body = 16 位深度图
KIND_DEPTH_RESULT = 6
KIND_INFO = 7             # 查询服务能力
KIND_INFO_RESULT = 8
KIND_ERROR = 99

KIND_NAMES = {
    KIND_PING: "PING", KIND_PONG: "PONG",
    KIND_DETECT: "DETECT", KIND_DETECT_RESULT: "DETECT_RESULT",
    KIND_DEPTH: "DEPTH", KIND_DEPTH_RESULT: "DEPTH_RESULT",
    KIND_INFO: "INFO", KIND_INFO_RESULT: "INFO_RESULT",
    KIND_ERROR: "ERROR",
}

MAX_BODY = 16 * 1024 * 1024  # 单报文上限，防恶意长度撑爆内存


class ProtocolError(Exception):
    """报文格式错误。"""


def encode(kind: int, seq: int, body: bytes) -> bytes:
    """把一个报文打包成字节流。"""
    if len(body) > MAX_BODY:
        raise ProtocolError(f"body 过大: {len(body)} > {MAX_BODY}")
    return struct.pack(HEADER_FMT, MAGIC, kind, len(body), seq) + body


def encode_json(kind: int, seq: int, obj: Any) -> bytes:
    """打包一个 JSON 报文。"""
    return encode(kind, seq, json.dumps(obj, ensure_ascii=False).encode("utf-8"))


def decode_header(buf: bytes) -> Tuple[int, int, int]:
    """解头部，返回 (kind, length, seq)。"""
    if len(buf) < HEADER_SIZE:
        raise ProtocolError(f"头部不完整: {len(buf)} < {HEADER_SIZE}")
    magic, kind, length, seq = struct.unpack(HEADER_FMT, buf[:HEADER_SIZE])
    if magic != MAGIC:
        raise ProtocolError(f"magic 错误: {magic!r} != {MAGIC!r}")
    if length > MAX_BODY:
        raise ProtocolError(f"body 长度异常: {length}")
    return kind, length, seq


def recv_exact(sock: socket.socket, n: int) -> bytes:
    """读满 n 字节。TCP 可能分片，必须循环读。"""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("对端关闭连接")
        buf.extend(chunk)
    return bytes(buf)


def recv_msg(sock: socket.socket) -> Tuple[int, int, bytes]:
    """读一个完整报文，返回 (kind, seq, body)。"""
    header = recv_exact(sock, HEADER_SIZE)
    kind, length, seq = decode_header(header)
    body = recv_exact(sock, length) if length > 0 else b""
    return kind, seq, body


def decode_json(body: bytes) -> Any:
    """解 JSON body。"""
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ProtocolError(f"JSON 解析失败: {e}") from e
