#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扫网段找鸭子：哪个 IP 的 9527 上跑着 XGO-Duck 的运行时。

    python3 scan_duck.py                     # 扫默认几个网段
    python3 scan_duck.py 172.20.10.0/28 192.168.1.0/24

找到就打一行：IP、version、mode、control_ready、电压。
只做 TCP 连接 + 一次 /api/status，不发指令。
"""

import concurrent.futures as cf
import ipaddress
import json
import socket
import sys
import urllib.request

DEFAULT_NETS = ["172.20.10.0/28", "192.168.1.0/24", "192.168.127.0/24"]
PORT = 9527


def port_open(ip, port=PORT, timeout=0.6):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        return s.connect_ex((str(ip), port)) == 0
    finally:
        s.close()


def status(ip):
    url = "http://%s:%d/api/status" % (ip, PORT)
    with urllib.request.urlopen(url, timeout=1.5) as r:
        return json.loads(r.read())


def main(argv):
    nets = argv[1:] or DEFAULT_NETS
    hosts = []
    for net in nets:
        hosts += [str(h) for h in ipaddress.ip_network(net, strict=False).hosts()]
    print("扫描 %d 个地址，端口 %d ……" % (len(hosts), PORT))
    found = []
    with cf.ThreadPoolExecutor(max_workers=96) as ex:
        futs = {ex.submit(port_open, h): h for h in hosts}
        for f in cf.as_completed(futs):
            h = futs[f]
            try:
                if f.result():
                    found.append(h)
            except Exception:
                pass
    if not found:
        print("没找到。先确认鸭子上电、连的是哪个 WiFi/网段")
        return 1
    for ip in sorted(found):
        try:
            st = status(ip)
            print("FOUND %s  版本=%s  mode=%s  control_ready=%s  电压=%sV  舵机=%d"
                  % (ip, st.get("version", "?"), st.get("mode"),
                     st.get("control_ready"), st.get("voltage_v"),
                     len(st.get("servo_ids") or [])))
        except Exception as exc:  # noqa: BLE001
            print("FOUND %s  但 /api/status 读不出来: %s" % (ip, exc))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
