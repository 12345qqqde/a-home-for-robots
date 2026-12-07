"""分辨"隧道断了"还是"节点答不上来"：同时看 ssh 进程存活 + HTTP 往返。"""
import json
import subprocess
import time
import urllib.request

N = "http://127.0.0.1:8766"


def ssh_pids():
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process -Filter \"Name='ssh.exe'\" | "
             "Where-Object {$_.CommandLine -like '*-N*-L*8766*'} | "
             "Select-Object -ExpandProperty ProcessId"],
            capture_output=True, text=True, timeout=10).stdout
        return [x.strip() for x in out.split() if x.strip().isdigit()]
    except Exception:
        return ["?"]


def hit(path, t=8):
    t0 = time.time()
    try:
        b = urllib.request.urlopen(N + path, timeout=t).read()
        return round(time.time() - t0, 2), len(b)
    except Exception as e:
        return round(time.time() - t0, 2), type(e).__name__


print("t   ssh_pid     health          brief", flush=True)
for i in range(24):
    pids = ssh_pids()
    h = hit("/api/health")
    b = hit("/api/brief")
    print("%3d %-10s %-16s %s" % (i * 3, ",".join(pids), h, b), flush=True)
    time.sleep(1)
