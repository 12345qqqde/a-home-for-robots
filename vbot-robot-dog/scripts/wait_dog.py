"""等狗回到热点：每 4 秒探一次 22 端口，通了就打印并退出。
用法: python scripts/wait_dog.py [max_secs]
"""
import socket
import sys
import time

MAX = float(sys.argv[1]) if len(sys.argv) > 1 else 300.0
IP, PORT = "192.168.43.7", 22
t0 = time.time()
n = 0
while time.time() - t0 < MAX:
    n += 1
    s = socket.socket()
    s.settimeout(2.0)
    try:
        s.connect((IP, PORT))
        print(f"DOG ONLINE after {time.time()-t0:.0f}s ({n} probes)", flush=True)
        s.close()
        sys.exit(0)
    except Exception:
        pass
    finally:
        try:
            s.close()
        except Exception:
            pass
    if n % 15 == 0:
        print(f"  ...still offline {time.time()-t0:.0f}s", flush=True)
    time.sleep(4)
print(f"DOG STILL OFFLINE after {MAX:.0f}s", flush=True)
sys.exit(1)
