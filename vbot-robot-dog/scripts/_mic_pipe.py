import socket
import sys

port = int(sys.argv[1]) if len(sys.argv) > 1 else 8768
s = socket.socket()
s.settimeout(10)
s.connect(("127.0.0.1", port))
out = sys.stdout.buffer
try:
    while True:
        d = s.recv(65536)
        if not d:
            break
        out.write(d)
        out.flush()
except Exception:
    pass
