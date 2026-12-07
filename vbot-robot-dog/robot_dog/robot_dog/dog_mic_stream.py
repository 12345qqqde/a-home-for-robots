#!/usr/bin/env python3
"""狗上运行：监听 TCP(8768)，把 /raw_audio_dump 的 ch0 PCM(16k mono int16) 推给连上来的客户端。
用法: python3 dog_mic_stream.py [端口=8768]
数据: data 是 6144 个 uint8 = 3072 个 int16，6 声道交错 16kHz，每帧 512 样本(32ms)。
"""
import array
import socket
import subprocess
import sys
import threading
import time

AORTA = "/opt/vita/aorta/bin/aorta"
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8768

clients = []
lock = threading.Lock()


def serve():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", PORT))
    srv.listen(4)
    print(f"[mic] 监听 0.0.0.0:{PORT}", flush=True)
    while True:
        c, a = srv.accept()
        c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        with lock:
            clients.append(c)
        print(f"[mic] 客户端 {a} 已连接，共 {len(clients)}", flush=True)


def broadcast(data):
    with lock:
        dead = []
        for c in clients:
            try:
                c.sendall(data)
            except OSError:
                dead.append(c)
        for c in dead:
            clients.remove(c)


def main():
    threading.Thread(target=serve, daemon=True).start()
    proc = subprocess.Popen([AORTA, "topic", "echo", "/raw_audio_dump"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    frames = 0
    buf = None
    for line in proc.stdout:
        s = line.strip()
        if buf is None:
            if s.startswith("data: ["):
                buf = [s[len("data: ["):]]
            continue
        done = s.endswith("]") or s.endswith("],")
        buf.append(s.rstrip(",").rstrip("]") if done else s)
        if not done:
            continue
        nums = []
        for part in buf:
            for tok in part.replace("[", " ").replace("]", " ").replace(",", " ").split():
                if tok.isdigit():
                    nums.append(int(tok))
        buf = None
        if not nums:
            continue
        b = bytes(nums[: (len(nums) // 6) * 6])
        a = array.array("h")
        a.frombytes(b)
        if sys.byteorder == "big":
            a.byteswap()
        broadcast(a[0::6].tobytes())
        frames += 1
        if frames % 100 == 0:
            print(f"[mic] frames={frames} clients={len(clients)}", flush=True)


if __name__ == "__main__":
    main()
