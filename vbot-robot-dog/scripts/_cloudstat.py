import urllib.request, struct, numpy as np
buf = urllib.request.urlopen("http://127.0.0.1:8900/api/cloud?since=0", timeout=40).read()
magic, seq, n, full = struct.unpack("<4sIIB", buf[:13])
off = 16
pts = np.frombuffer(buf[off:off+n*16], dtype=np.uint8).reshape(n,16)
xyz = pts[:,:12].view(np.float32).reshape(n,3)
print("magic", magic, "seq", seq, "n", n, "full", full)
print("x", round(float(xyz[:,0].min()),2), round(float(xyz[:,0].max()),2))
print("y", round(float(xyz[:,1].min()),2), round(float(xyz[:,1].max()),2))
print("z", round(float(xyz[:,2].min()),2), round(float(xyz[:,2].max()),2))
print("median", np.round(np.median(xyz,axis=0),2))
