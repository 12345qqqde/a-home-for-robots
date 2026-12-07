#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dog_h265_push.py - 狗端 H265 直采推流（纯 Python + zenoh）

为什么这么做（实测数据）：
  - /get_jpeg_images 服务每次要 JPEG 编码，单次 0.6s（负载高时）→ 上限 14fps
  - /image_*_raw/h265 话题硬件编码，30fps、quarter 1KB/帧、几乎不占 CPU
  - 裸 TCP 反向带宽 289 KB/s，双路 quarter(31+33KB/s) 完全够

协议：magic b'VBH1'
  每帧: u8 ch | u32 len | u32 ts_ms | bytes h265_payload

用法（狗上）：
  python3 dog_h265_push.py <laptop_ip> <port> [res] [fps_limit]
  res: q(quarter 默认) / h(half) / f(full)
"""
import os
import socket
import struct
import sys
import threading
import time

import zenoh

MAGIC = b"VBH1"
ROUTER = "tcp/127.0.0.1:7448"
KEY_PREFIX = "aorta/default/pub"

RES_MAP = {
    "q": ("quarter", 30),
    "h": ("half", 30),
    "f": ("full", 25),
}

LOCK = threading.Lock()
LATEST = {0: (b"", 0), 1: (b"", 0)}   # ch -> (payload, ts_ms)
SEQ = [0]
STOP = threading.Event()
STATS = {"n": 0, "t0": 0.0, "sent": 0, "err": "", "sub_err": ""}


def subscriber(zs, ch, suffix, fps_limit):
    key = "%s/image_%s_raw/h265_%s" % (KEY_PREFIX, "left" if ch == 0 else "right", suffix)
    # 容差 0.75：帧间隔正好等于限制时不能因抖动丢掉整帧（否则 30 会被砍到 20）
    min_dt = (1.0 / fps_limit) * 0.75 if fps_limit else 0.0
    last = 0.0
    try:
        sub = zs.declare_subscriber(key)
    except Exception as e:  # noqa: BLE001
        with LOCK:
            STATS["sub_err"] = "%s: %s" % (key, e)
        print("[h265] 订阅失败 %s: %s" % (key, e), flush=True)
        return
    print("[h265] 订阅 %s" % key, flush=True)
    for sample in sub:
        if STOP.is_set():
            break
        now = time.time()
        if min_dt and (now - last) < min_dt:
            continue
        last = now
        try:
            p = bytes(sample.payload)
        except Exception:  # noqa: BLE001
            continue
        if not p:
            continue
        ts = int(now * 1000) & 0xFFFFFFFF
        with LOCK:
            LATEST[ch] = (p, ts)
            SEQ[0] += 1
            STATS["n"] += 1
            STATS["sub_err"] = ""


def sender(host, port):
    sock = None
    sent_ts = {0: -1, 1: -1}   # 每通道已发出的最新时间戳，避免重复推同一帧
    while not STOP.is_set():
        if sock is None:
            try:
                sock = socket.create_connection((host, port), timeout=6)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sock.sendall(MAGIC)
                sent_ts = {0: -1, 1: -1}
                print("[h265] 已连接 %s:%d" % (host, port), flush=True)
            except Exception as e:  # noqa: BLE001
                print("[h265] 连接失败 %s" % type(e).__name__, flush=True)
                time.sleep(2.0)
                continue
        try:
            with LOCK:
                snap = {0: LATEST[0], 1: LATEST[1]}
            pkt = b""
            for ch in (0, 1):
                p, ts = snap[ch]
                if not p or ts == sent_ts[ch]:
                    continue
                sent_ts[ch] = ts
                pkt += struct.pack(">BII", ch, len(p), ts) + p
            if not pkt:
                time.sleep(0.003)
                continue
            sock.sendall(pkt)
            with LOCK:
                STATS["sent"] += len(pkt)
                if not STATS["t0"]:
                    STATS["t0"] = time.time()
        except (BrokenPipeError, ConnectionResetError, OSError) as e:
            print("[h265] 断开 %s" % type(e).__name__, flush=True)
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
            n, t0, sent, err, se = (STATS["n"], STATS["t0"], STATS["sent"],
                                    STATS["err"], STATS["sub_err"])
        el = (time.time() - t0) if t0 else 0
        fps = (n / el) if el > 0.5 else 0
        kbs = (sent / el / 1024) if el > 0.5 else 0
        print("[stats] 收到 %d 帧 %.1f fps 推送 %.0f KB/s err=%s %s"
              % (n, fps, kbs, err or "-", se or ""), flush=True)


def main():
    host = sys.argv[1] if len(sys.argv) > 1 else "192.168.43.4"
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 9110
    res = (sys.argv[3] if len(sys.argv) > 3 else "q").lower()
    fps_limit = float(sys.argv[4]) if len(sys.argv) > 4 else 0
    suffix, _default = RES_MAP.get(res, RES_MAP["q"])

    print("[h265] 目标 %s:%d res=%s(%s) fps_limit=%s"
          % (host, port, res, suffix, fps_limit or "不限"), flush=True)

    # 必须用官方配置（含 namespace 与 EDU 认证），手工构造会连不上
    cfg_path = os.environ.get("ZENOH_SESSION_CONFIG_URI",
                              "/opt/vita/aorta/edu/edu_session.json5")
    try:
        cfg = zenoh.Config.from_file(cfg_path)
        print("[h265] 配置 %s" % cfg_path, flush=True)
    except Exception as e:  # noqa: BLE001
        print("[h265] 配置读取失败 %s: %s" % (cfg_path, e), flush=True)
        cfg = zenoh.Config()
    zs = zenoh.open(cfg)
    print("[h265] zenoh 会话已建立", flush=True)

    threading.Thread(target=subscriber, args=(zs, 0, suffix, fps_limit),
                     name="subL", daemon=True).start()
    threading.Thread(target=subscriber, args=(zs, 1, suffix, fps_limit),
                     name="subR", daemon=True).start()
    threading.Thread(target=sender, args=(host, port), name="send", daemon=True).start()
    threading.Thread(target=stats_loop, name="stats", daemon=True).start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        STOP.set()
        zs.close()


if __name__ == "__main__":
    main()
