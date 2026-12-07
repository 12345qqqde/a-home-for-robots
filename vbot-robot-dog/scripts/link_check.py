# -*- coding: utf-8 -*-
"""端到端链路体检：笔记本端口 → SSH 隧道 → 狗 node → 各数据源新鲜度。"""
import json, socket, subprocess, time, urllib.request

def port(host, p, t=2.5):
    try:
        s = socket.create_connection((host, p), timeout=t); s.close(); return True
    except Exception:
        return False

def get(u, t=10):
    t0 = time.time()
    try:
        b = urllib.request.urlopen(u, timeout=t).read()
        return (time.time()-t0)*1000, b
    except Exception as e:
        return (time.time()-t0)*1000, ("ERR " + str(e)[:70]).encode()

print("=== 笔记本端口 ===")
for p in (8766, 8770, 8900, 8901, 18766, 8910):
    print("  127.0.0.1:%-6d %s" % (p, port("127.0.0.1", p)))
print("  狗 192.168.43.7:22 %s" % port("192.168.43.7", 22, 5))

print("\n=== SSH 隧道进程 ===")
ps = ("Get-CimInstance Win32_Process -Filter \"Name='ssh.exe'\" | "
      "ForEach-Object { $_.CommandLine }")
r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                   capture_output=True, text=True, timeout=40)
for ln in (r.stdout or "").splitlines():
    if ln.strip():
        print("  " + ln.strip()[:150])

print("\n=== 经隧道直取狗 node ===")
for path in ("/api/health", "/api/brief"):
    ms, b = get("http://127.0.0.1:18766" + path, 12)
    if b.startswith(b"ERR"):
        print("  %-12s %6.0fms %s" % (path, ms, b.decode()[:80])); continue
    print("  %-12s %6.0fms %dB" % (path, ms, len(b)))
    if path == "/api/health":
        h = json.loads(b)
        print("     uptime=%ss children=%s threads=%s" %
              (h.get("uptime_s"), h.get("children"), h.get("system_threads")))
        for k, v in (h.get("streams") or {}).items():
            print("     %-11s msgs=%-7s age=%-8s alive=%-5s restarts=%s" %
                  (k, v.get("msgs"), v.get("age_s"), v.get("alive"), v.get("restarts")))
        print("     errors:", h.get("errors"))
    else:
        d = json.loads(b)
        print("     lidar=%d点 pose=%s age=%s" %
              (len(d.get("lidar") or []), d.get("pose"), d.get("age_s")))
        print("     bms=%s loco=%s" % (d.get("bms"), d.get("locomotion")))

print("\n=== 大屏自己看到的数据 ===")
for path in ("/api/state", "/api/fused"):
    ms, b = get("http://127.0.0.1:8900" + path, 12)
    if b.startswith(b"ERR"):
        print("  %-12s %s" % (path, b.decode()[:80])); continue
    d = json.loads(b)
    if path == "/api/state":
        print("  state: points=%s seq=%s decayed=%s posture=%s soc=%s lidar=%s" %
              (d.get("points"), d.get("seq"), d.get("decayed"),
               d.get("posture"), d.get("soc"), d.get("lidar")))
    else:
        pm = (d.get("patrol") or {})
        print("  fused: patrol.state=%s data_age=%s" % (pm.get("state"), pm.get("data_age")))

print("\n=== 图像（相机链路）===")
for path in ("/api/left.jpg", "/api/depth.png"):
    ms, b = get("http://127.0.0.1:8901" + path, 12)
    print("  %-16s %6.0fms %dB" % (path, ms, len(b)))