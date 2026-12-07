# -*- coding: utf-8 -*-
"""扫描热点网段 192.168.43.0/24 上开放 22/8766/8767 的主机。"""
import socket
import threading
import time

HOSTS = [f"192.168.43.{i}" for i in range(1, 255)]
PORTS = (22, 8766, 8767)
found = []


def probe(ip, port):
    try:
        s = socket.socket()
        s.settimeout(0.4)
        if s.connect_ex((ip, port)) == 0:
            found.append((ip, port))
        s.close()
    except OSError:
        pass


threads = []
t0 = time.time()
for ip in HOSTS:
    for port in PORTS:
        t = threading.Thread(target=probe, args=(ip, port))
        t.daemon = True
        t.start()
        threads.append(t)
        if len(threads) % 200 == 0:
            time.sleep(0.02)
for t in threads:
    t.join(timeout=2)
for ip, port in sorted(found):
    print(f"{ip}:{port}")
print(f"耗时 {time.time()-t0:.1f}s")
