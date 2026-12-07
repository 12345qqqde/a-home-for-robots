import socket, concurrent.futures as cf, time
t0=time.time()
def probe(i):
    ip=f"192.168.43.{i}"
    for port in (22, 80, 8888):
        s=socket.socket(); s.settimeout(0.25)
        try:
            if s.connect_ex((ip,port))==0: return (ip,port)
        except Exception: pass
        finally: s.close()
    return None
hits=[]
with cf.ThreadPoolExecutor(128) as ex:
    for r in ex.map(probe, range(1,255)):
        if r: hits.append(r)
print("hits:", hits, "elapsed %.1fs"%(time.time()-t0))
