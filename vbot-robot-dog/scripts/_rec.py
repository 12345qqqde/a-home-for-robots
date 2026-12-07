import socket
import struct
import sys
import time

port = int(sys.argv[1]) if len(sys.argv) > 1 else 8768
secs = float(sys.argv[2]) if len(sys.argv) > 2 else 2.0
out = sys.argv[3] if len(sys.argv) > 3 else "/tmp/mic.wav"
need = int(16000 * 2 * secs)
buf = bytearray()
s = socket.socket()
s.settimeout(12)
s.connect(("127.0.0.1", port))
t = time.time()
while len(buf) < need and time.time() - t < secs + 6:
    try:
        d = s.recv(65536)
        if not d:
            break
        buf.extend(d)
    except socket.timeout:
        break
s.close()
data = bytes(buf[:need])
with open(out, "wb") as f:
    # wav header: 16k mono 16bit
    f.write(b"RIFF")
    f.write(struct.pack("<I", 36 + len(data)))
    f.write(b"WAVEfmt ")
    f.write(struct.pack("<IHHIIHH", 16, 1, 1, 16000, 32000, 2, 16))
    f.write(b"data")
    f.write(struct.pack("<I", len(data)))
    f.write(data)
print("saved", out, len(data), "bytes")
