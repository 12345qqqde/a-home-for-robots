"""通过 SSH 隧道连到机器狗的 zenoh 路由器，列出可用主题。

为什么需要隧道：狗的 zenohd 监听 0.0.0.0:7447，但防火墙挡住了 wlan0，
EDU 路由 7448 只绑了 eth0/eth1。SSH（vbot/vbot）能进，所以走隧道。
"""
from __future__ import annotations

import json
import socket
import threading
import time
from typing import Dict, List

import paramiko

DOG = "192.168.43.7"
USER, PASS = "vbot", "vbot"
LOCAL_PORT = 17447
REMOTE = ("127.0.0.1", 7447)


def start_forward() -> paramiko.SSHClient:
    """本地监听 LOCAL_PORT，转发到狗的 127.0.0.1:7447。"""
    cli = paramiko.SSHClient()
    cli.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    cli.connect(DOG, 22, username=USER, password=PASS, timeout=10,
                allow_agent=False, look_for_keys=False)
    transport = cli.get_transport()

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", LOCAL_PORT))
    srv.listen(16)

    def pipe(a: socket.socket, b: socket.socket) -> None:
        try:
            while True:
                d = a.recv(65536)
                if not d:
                    break
                b.sendall(d)
        except Exception:
            pass
        finally:
            for s in (a, b):
                try:
                    s.close()
                except Exception:
                    pass

    def accept_loop() -> None:
        while True:
            try:
                c, _ = srv.accept()
            except Exception:
                return
            try:
                ch = transport.open_channel("direct-tcpip", REMOTE, ("127.0.0.1", 0))
            except Exception:
                c.close()
                continue
            threading.Thread(target=pipe, args=(c, ch), daemon=True).start()
            threading.Thread(target=pipe, args=(ch, c), daemon=True).start()

    threading.Thread(target=accept_loop, daemon=True).start()
    return cli


def main() -> int:
    cli = start_forward()
    print(f"SSH 隧道：127.0.0.1:{LOCAL_PORT} → 狗 {REMOTE[0]}:{REMOTE[1]}")
    time.sleep(0.5)

    import zenoh

    conf = zenoh.Config()
    conf.insert_json5("mode", json.dumps("client"))
    conf.insert_json5("connect/endpoints", json.dumps([f"tcp/127.0.0.1:{LOCAL_PORT}"]))
    conf.insert_json5("scouting/multicast/enabled", json.dumps(False))
    s = zenoh.open(conf)
    print("已连上 zenoh，订阅全部主题 10 秒…")

    seen: Dict[str, int] = {}
    sizes: Dict[str, int] = {}

    def cb(sample):
        k = str(sample.key_expr)
        seen[k] = seen.get(k, 0) + 1
        sizes[k] = max(sizes.get(k, 0), len(sample.payload))

    sub = s.declare_subscriber("**", cb)
    time.sleep(10)
    sub.undeclare()

    print(f"\n收到 {len(seen)} 个主题：")
    for k, n in sorted(seen.items(), key=lambda x: -x[1])[:60]:
        print(f"  {n:6d} 次  最大 {sizes[k]:8d} 字节  {k}")
    s.close()
    cli.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
