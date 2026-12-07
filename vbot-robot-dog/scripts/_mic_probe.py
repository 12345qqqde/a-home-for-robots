import socket
import time
import sys

port = int(sys.argv[1]) if len(sys.argv) > 1 else 8768
secs = float(sys.argv[2]) if len(sys.argv) > 2 else 3.0
s = socket.socket()
s.settimeout(3)
try:
    s.connect(("127.0.0.1", port))
except Exception as e:
    print("connect fail", e)
    raise SystemExit(1)
n = 0
t = time.time()
while time.time() - t < secs:
    try:
        d = s.recv(65536)
        if not d:
            break
        n += len(d)
    except socket.timeout:
        break
print("bytes", n, "secs", round(time.time() - t, 2))
