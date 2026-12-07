import socket, concurrent.futures as cf
IP = "192.168.43.7"
def probe(p):
    s = socket.socket(); s.settimeout(0.35)
    try:
        if s.connect_ex((IP, p)) == 0: return p
    except Exception: pass
    finally: s.close()
open_ports = []
with cf.ThreadPoolExecutor(256) as ex:
    for r in ex.map(probe, range(1, 20001)):
        if r: open_ports.append(r)
print("OPEN:", open_ports)
