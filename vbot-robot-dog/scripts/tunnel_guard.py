#!/usr/bin/env python3
"""tunnel_guard.py —— SSH 隧道守护（autossh 模式）。

为什么必须有它：狗在 NAT 后面。实测 SSH_CONNECTION=192.168.43.4 → 192.168.127.2，
即热点侧的 192.168.43.7 只把 **22 端口** 转发到狗的内网口，8766 根本没有映射。
所以 HTTP 必须走 SSH 隧道，没有"直连"这个选项。隧道就成了控制环的单点，
必须有人守着它：进程死了要拉起，进程活着但连接死了也要拉起。

用法：python scripts/tunnel_guard.py [--port 8766] [--host dog]
"""
import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tunnel_guard.log")


def log(msg):
    line = time.strftime("[%H:%M:%S] ") + msg
    print(line, flush=True)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def port_open(port, t=2.0):
    s = socket.socket()
    s.settimeout(t)
    try:
        s.connect(("127.0.0.1", port))
        return True
    except Exception:
        return False
    finally:
        s.close()


def health_ok(port, t=14.0):
    """隧道可能"进程活着连接已死"，必须真发一次 HTTP 才算数。

    判据：/api/health 能回一段可解析的 JSON 就算活 —— 各服务回报的
    字段不一样（dog_node 带 streams，dog_voice 只回 ok/t），写死要求
    h.get("streams") 会让 8767(dog_voice) 永远被判死，守护每 ~30s
    杀一次好隧道（审计实测 21:29~21:41 连续重建）。

    超时要给够：狗 load 常年 15~20，节点偶尔 5~8s 才答上来。
    之前用 6s 超时 → 把健康隧道误判成死链 → 反复杀了重建，
    反而制造出真正的中断（实测每 20s 抖一次）。
    """
    try:
        b = urllib.request.urlopen(
            "http://127.0.0.1:%d/api/health" % port, timeout=t).read()
        json.loads(b)
        return True
    except Exception:
        return False


def kill_all_tunnels(port):
    """只杀自己那个不够：历史遗留的 ssh -L 会占着端口装死。全部清掉。

    匹配整段转发规格 `-L <port>:127.0.0.1:<port>`，不是子串：
    子串 `*8767*` 会连 18767（视频口）隧道一起误杀 —— 18767 里
    恰好含 "8767" 这串数字（审计指出）。start_ssh 生成的命令行
    正是这个形状，精确匹配不影响正常杀换。
    """
    try:
        fw = "*-L %d:127.0.0.1:%d*" % (port, port)
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process -Filter \"Name='ssh.exe'\" | "
             "Where-Object {$_.CommandLine -like '%s'} | "
             "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
             % fw],
            capture_output=True, text=True, timeout=20)
        return out.returncode
    except Exception:
        return -1


def start_ssh(host, port):
    return subprocess.Popen(
        ["ssh", "-o", "ConnectTimeout=8",
         "-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=3",
         "-o", "ExitOnForwardFailure=yes", "-o", "BatchMode=yes",
         "-N", "-L", "%d:127.0.0.1:%d" % (port, port), host],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--host", default="dog")
    a = ap.parse_args()
    proc = None
    fails = 0
    born = 0.0
    log("tunnel_guard 启动 port=%d host=%s" % (a.port, a.host))
    kill_all_tunnels(a.port)
    time.sleep(1)
    while True:
        alive = proc is not None and proc.poll() is None
        if not alive:
            if proc is not None:
                log("ssh 进程退出 rc=%s，重启" % proc.returncode)
            kill_all_tunnels(a.port)
            time.sleep(1)
            proc = start_ssh(a.host, a.port)
            born = time.time()
            log("ssh 起 pid=%s" % proc.pid)
            time.sleep(6)
            fails = 0
            continue
        if health_ok(a.port):
            if fails:
                log("隧道恢复正常")
            fails = 0
            time.sleep(8)
            continue
        fails += 1
        # 连续 3 次失败、且这条隧道至少活过 25s 才动手，避免抖动误杀
        if fails >= 3 and time.time() - born > 25:
            log("隧道健康检查连续 %d 次失败 → 全部清掉重连" % fails)
            kill_all_tunnels(a.port)
            try:
                proc.kill()
            except Exception:
                pass
            proc = None
            fails = 0
            time.sleep(2)
        else:
            time.sleep(4)


if __name__ == "__main__":
    main()
