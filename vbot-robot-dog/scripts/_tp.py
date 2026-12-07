import subprocess
import sys
import time

ssh = ["ssh", "-o", "ConnectTimeout=6", "dog"]
tests = [
    ("ssh-dd-200k", "dd if=/dev/zero bs=1024 count=200 2>/dev/null"),
    ("ssh-cat-200k", "head -c 200000 /dev/zero"),
]
for name, cmd in tests:
    t = time.time()
    p = subprocess.run(ssh + [cmd], capture_output=True)
    dt = time.time() - t
    n = len(p.stdout or b"")
    print(name, "bytes", n, "%.2fs" % dt, "=%.1f KB/s" % ((n / 1024) / dt if dt else 0))

# mic pipe throughput over 5s
p = subprocess.Popen(ssh + ["python3 -u /tmp/_mic_pipe.py 8768"],
                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
n = 0
t = time.time()
while time.time() - t < 5.0:
    d = p.stdout.read1(65536)
    if not d:
        break
    n += len(d)
p.kill()
print("mic-pipe bytes", n, "in %.2fs" % (time.time() - t), "=%.1f KB/s" % ((n / 1024) / (time.time() - t)))
