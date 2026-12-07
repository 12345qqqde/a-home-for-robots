# -*- coding: utf-8 -*-
"""net_probe.py —— 量测到狗的链路：SSH 原始吞吐 + 隧道 HTTP 各档大小耗时。

判据：如果 ssh 传 25KB 很快而隧道 HTTP 超时，问题在端口转发；
如果 ssh 本身也慢，问题在狗的网络/负载。
"""
import subprocess
import time
import urllib.request

OP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ssh(cmd, timeout=45):
    t = time.time()
    try:
        r = subprocess.run(["ssh", "-n", "-o", "ConnectTimeout=10", "dog", cmd],
                           capture_output=True, timeout=timeout)
        return round(time.time() - t, 2), len(r.stdout), r.returncode
    except subprocess.TimeoutExpired:
        return None, 0, -1


print("=== SSH 原始吞吐 ===")
for label, remote in [
        ("echo", "echo hi"),
        ("cam 25KB", "cat /tmp/_c.jpg"),
        ("state 150KB", "head -c 150000 /tmp/_s.json"),
        ("threads", "ps -eL | wc -l"),
        ("loadavg", "cat /proc/loadavg"),
]:
    dt, n, rc = ssh(remote)
    print(f"  {label:<14} {('TIMEOUT' if dt is None else f'{dt:5.2f}s')}  {n}B  rc={rc}")

print("\n=== 隧道 HTTP ===")
for path in ("/api/mapmeta", "/api/left.jpg", "/api/state"):
    t = time.time()
    try:
        b = OP.open("http://127.0.0.1:8766" + path, timeout=30).read()
        print(f"  {path:<14} {time.time()-t:5.2f}s  {len(b)}B")
    except Exception as e:
        print(f"  {path:<14} ERR {type(e).__name__} after {time.time()-t:.2f}s")
