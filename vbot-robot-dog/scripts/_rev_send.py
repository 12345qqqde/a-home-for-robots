#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从狗向笔记本主动发数据，测反向裸 TCP 吞吐"""
import socket
import sys
import time

host = sys.argv[1] if len(sys.argv) > 1 else "192.168.43.4"
port = int(sys.argv[2]) if len(sys.argv) > 2 else 9100
secs = float(sys.argv[3]) if len(sys.argv) > 3 else 3.0

s = socket.create_connection((host, port), timeout=6)
data = b"x" * 65536
t0 = time.time()
n = 0
while time.time() - t0 < secs:
    s.sendall(data)
    n += len(data)
el = time.time() - t0
s.close()
print("狗发出 %d bytes in %.2fs = %.0f KB/s" % (n, el, n / el / 1024))
