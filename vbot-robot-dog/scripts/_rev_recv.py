import socket, time
l = socket.socket(); l.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
l.bind(("0.0.0.0", 9100)); l.listen(1); l.settimeout(15)
c, a = l.accept()
print("连接来自", a)
t0 = time.time(); n = 0
while time.time() - t0 < 5:
    d = c.recv(65536)
    if not d: break
    n += len(d)
el = time.time() - t0
c.close(); l.close()
print("笔记本收到 %d bytes in %.2fs = %.0f KB/s" % (n, el, n/el/1024))
