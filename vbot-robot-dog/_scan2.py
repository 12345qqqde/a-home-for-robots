import socket, concurrent.futures as cf, time
def probe(args):
    ip, port, to = args
    s = socket.socket(); s.settimeout(to)
    try:
        return (ip, port) if s.connect_ex((ip, port)) == 0 else None
    except Exception:
        return None
    finally:
        s.close()

jobs = [(f"169.254.56.{i}", 22, 0.45) for i in range(1, 255)]
jobs += [("192.168.43.7", 22, 2.0), ("10.20.40.36", 22, 2.0)]
t0 = time.time(); hits = []
with cf.ThreadPoolExecutor(128) as ex:
    for r in ex.map(probe, jobs):
        if r: hits.append(r)
print("hits:", hits, "%.1fs" % (time.time()-t0))
