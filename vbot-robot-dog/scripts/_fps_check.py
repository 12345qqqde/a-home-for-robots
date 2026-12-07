import socket
import time
import json

HOST, PORT = "127.0.0.1", 8769


def http_get(path, timeout=8.0):
    s = socket.create_connection((HOST, PORT), timeout=timeout)
    s.sendall(("GET %s HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n" % path).encode())
    buf = b""
    while True:
        c = s.recv(65536)
        if not c:
            break
        buf += c
    s.close()
    head, _, body = buf.partition(b"\r\n\r\n")
    return body


def mjpeg_fps(eye, secs=3.0):
    """按 multipart boundary 计数。每次只统计新到达的部分，不重复计数。"""
    s = socket.create_connection((HOST, PORT), timeout=10)
    s.sendall(("GET /api/%s.mjpg HTTP/1.1\r\nHost: x\r\n\r\n" % eye).encode())
    buf = b""
    frames = 0
    t0 = time.time()
    while b"\r\n\r\n" not in buf:
        c = s.recv(65536)
        if not c:
            s.close()
            return 0.0
        buf += c
    buf = buf.split(b"\r\n\r\n", 1)[1]
    while time.time() - t0 < secs:
        try:
            c = s.recv(65536)
        except socket.timeout:
            break
        if not c:
            break
        buf += c
        n = buf.count(b"--frame")
        if n:
            frames += n
            # 裁掉已计数的边界，防止同一 boundary 被反复统计
            buf = buf[buf.rfind(b"--frame") + 7 :]
    s.close()
    return frames / (time.time() - t0)


if __name__ == "__main__":
    for _ in range(3):
        try:
            h = json.loads(http_get("/api/health"))
            print("health: fps=%.1f kbs=%.1f connected=%s right=%s peer=%s"
                  % (h["fps"], h["kbs"], h["connected"], h["right"], h["peer"]))
            break
        except Exception as e:
            print("health retry:", str(e)[:40])
            time.sleep(2)
    for eye in ("left", "right"):
        try:
            print("%-5s MJPEG %.1f fps" % (eye, mjpeg_fps(eye)))
        except Exception as e:
            print("%-5s ERR %s" % (eye, str(e)[:50]))
        time.sleep(0.5)
