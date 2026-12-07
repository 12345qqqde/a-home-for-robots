# -*- coding: utf-8 -*-
import time
import urllib.request

for port in (8766, 8770):
    for ep in ("/api/brief", "/api/cloud", "/api/map", "/api/mapmeta"):
        try:
            t0 = time.time()
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{ep}", timeout=20) as r:
                b = r.read()
            print(f"{port}{ep:14s} {(time.time()-t0)*1000:7.0f}ms {len(b):8d}B")
        except Exception as e:
            print(f"{port}{ep:14s} FAIL {type(e).__name__}")