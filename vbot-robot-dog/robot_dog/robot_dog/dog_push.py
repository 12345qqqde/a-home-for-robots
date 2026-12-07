#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dog_push.py - 狗端主动推流客户端（绕开 SSH 隧道与防火墙）

实测依据：
  - SSH 隧道吞吐仅 129 KB/s（加密+单流窗口限制）
  - 裸 TCP 反向（狗→笔记本）实测 289 KB/s，快 2.2 倍
  - 相机 JPEG 服务单次 0.121s，并发可到 14.7 fps
  - Q80 双通道 54 KB/帧（只能 2.7fps）；Q20 双通道 17.7 KB/帧（可 16fps）

协议（简单二进制，无加密开销）：
  magic  : b'VBS1'
  per frame:
    u8  ch        (0=left, 1=right)
    u32 len       (big-endian JPEG 长度)
    bytes jpeg

用法（狗上）：
  python3 dog_push.py <laptop_ip> <port> [quality] [workers]
"""
import json
import socket
import re
import struct
import subprocess
import sys
import threading
import time

AORTA = "/opt/vita/aorta/bin/aorta"
MAGIC = b"VBS1"

QUALITY = 45
NUM_WORKERS = 6
LOCK = threading.Lock()
LATEST = {0: b"", 1: b"", 2: 0.0}   # ch -> jpeg, 2 -> seq
SEQ = [0]
STOP = threading.Event()
STATS = {"n": 0, "t0": 0.0, "err": "", "sent": 0}


def req_body(q):
    return ('{"request":[{"channel_id":0,"width":480,"height":270,"quality":%d,"undistort":false},'
            '{"channel_id":1,"width":480,"height":270,"quality":%d,"undistort":false}]}' % (q, q))


def parse_jpegs(stdout):
    """从 aorta service call 文本输出抠出两段 JPEG。"""
    i = stdout.find(b"response:")
    if i < 0:
        return None, None
    body = stdout[i:]
    out, k = [], 0
    while k < len(body) and len(out) < 2:
        j = body.find(b"data: [", k)
        if j < 0:
            break
        try:
            end = body.index(b"]", j)
        except ValueError:
            break
        nums = body[j + 8:end].split(b",")
        try:
            arr = bytes(int(x) for x in nums if x.strip())
        except ValueError:
            k = end + 1
            continue
        if arr:
            out.append(arr)
        k = end + 1
    if not out:
        return None, None
    return out[0], (out[1] if len(out) > 1 else out[0])


def capture_loop(q):
    body = req_body(q)
    while not STOP.is_set():
        try:
            p = subprocess.run([AORTA, "service", "call", "/get_jpeg_images", body],
                               capture_output=True, timeout=15)
            if p.returncode == 0:
                L, R = parse_jpegs(p.stdout)
                if L:
                    with LOCK:
                        if R and R != LATEST[1]:
                            LATEST[1] = R
                            SEQ[0] += 1
                        if L != LATEST[0]:
                            LATEST[0] = L
                            SEQ[0] += 1
                        LATEST[2] = SEQ[0]
                        STATS["n"] += 1
                        STATS["err"] = ""
            else:
                with LOCK:
                    STATS["err"] = "rc=%s" % p.returncode
        except Exception as e:  # noqa: BLE001
            with LOCK:
                STATS["err"] = "%s: %s" % (type(e).__name__, e)
            time.sleep(0.1)


def sender(host, port):
    """连上笔记本，持续推送最新帧。断线自动重连。"""
    sock = None
    last_seq = -1
    while not STOP.is_set():
        if sock is None:
            try:
                sock = socket.create_connection((host, port), timeout=6)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sock.sendall(MAGIC)
                last_seq = -1
                with LOCK:
                    STATS["err"] = ""
                print("[push] 已连接 %s:%d" % (host, port), flush=True)
            except Exception as e:  # noqa: BLE001
                print("[push] 连接失败 %s: %s" % (type(e).__name__, e), flush=True)
                time.sleep(2.0)
                continue
        try:
            with LOCK:
                L, R, seq = LATEST[0], LATEST[1], LATEST[2]
            if seq == last_seq or not L:
                time.sleep(0.012)
                continue
            last_seq = seq
            pkt = b""
            if L:
                pkt += struct.pack(">BI", 0, len(L)) + L
            if R:
                pkt += struct.pack(">BI", 1, len(R)) + R
            sock.sendall(pkt)
            with LOCK:
                STATS["sent"] += len(pkt)
                if not STATS["t0"]:
                    STATS["t0"] = time.time()
        except (BrokenPipeError, ConnectionResetError, OSError) as e:
            print("[push] 断开 %s" % type(e).__name__, flush=True)
            try:
                sock.close()
            except Exception:  # noqa: BLE001
                pass
            sock = None
            time.sleep(1.0)
    if sock:
        try:
            sock.close()
        except Exception:  # noqa: BLE001
            pass


def stats_loop():
    while not STOP.is_set():
        time.sleep(5)
        with LOCK:
            n, t0, err, sent = STATS["n"], STATS["t0"], STATS["err"], STATS["sent"]
        el = (time.time() - t0) if t0 else 0
        fps = (n / el) if el > 0.5 else 0
        kbs = (sent / el / 1024) if el > 0.5 else 0
        print("[stats] 采集 %d 帧 fps=%.1f 推送 %.0f KB/s err=%s" % (n, fps, kbs, err or "-"),
              flush=True)


def main():
    host = sys.argv[1] if len(sys.argv) > 1 else "192.168.43.4"
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 9110
    q = int(sys.argv[3]) if len(sys.argv) > 3 else QUALITY
    workers = int(sys.argv[4]) if len(sys.argv) > 4 else NUM_WORKERS

    print("[push] 目标 %s:%d quality=%d workers=%d" % (host, port, q, workers), flush=True)
    for i in range(workers):
        threading.Thread(target=capture_loop, args=(q,), name="cap%d" % i, daemon=True).start()
        time.sleep(0.04)
    threading.Thread(target=sender, args=(host, port), name="send", daemon=True).start()
    threading.Thread(target=stats_loop, name="stats", daemon=True).start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        STOP.set()


if __name__ == "__main__":
    main()
