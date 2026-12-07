import socket, concurrent.futures
def probe(ip):
    s = socket.socket(); s.settimeout(0.35)
    try:
        if s.connect_ex((ip, 22)) == 0: return ip
    except Exception: pass
    finally: s.close()
    return None
ips = [f"10.20.40.{i}" for i in range(1, 255)]
with concurrent.futures.ThreadPoolExecutor(128) as ex:
    hits = [r for r in ex.map(probe, ips) if r]
print("SSH hosts:", hits)
