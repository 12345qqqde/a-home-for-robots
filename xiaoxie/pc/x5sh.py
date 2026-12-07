# -*- coding: utf-8 -*-
"""x5sh.py - 从电脑上给 RDK X5 发命令 / 传文件 (SSH).

用法 (本机用 py -3.10):
  py -3.10 x5sh.py lsusb                         # 执行一条命令, 打印输出
  py -3.10 x5sh.py "python3 -c 'import torch'"    # 复杂命令加引号
  py -3.10 x5sh.py --put 本地文件 远端路径         # 上传
  py -3.10 x5sh.py --get 远端路径 本地文件         # 下载

地址必须自己提供 (不写死, 免得误连别人的板子):
  Windows:  set X5_HOST=192.168.1.50
  Linux/Mac: export X5_HOST=192.168.1.50
可选: X5_USER (默认 root) / X5_PASS (默认 root) / X5_PORT (默认 22)。
"""
import os
import sys
import paramiko

HOST = os.environ.get("X5_HOST", "")
USER = os.environ.get("X5_USER", "root")
PASS = os.environ.get("X5_PASS", "root")
PORT = int(os.environ.get("X5_PORT", "22"))


def connect(timeout=8):
    if not HOST:
        raise RuntimeError('没有设置 X5 地址: 先 set X5_HOST=<板子IP> (Windows) 或 export X5_HOST=...')
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, port=PORT, username=USER, password=PASS, timeout=timeout,
              banner_timeout=timeout, auth_timeout=timeout, look_for_keys=False, allow_agent=False)
    return c


def run(c, cmd, timeout=600):
    _, out, err = c.exec_command(cmd, timeout=timeout)
    o = out.read().decode("utf-8", errors="replace")
    e = err.read().decode("utf-8", errors="replace")
    rc = out.channel.recv_exit_status()
    return rc, o, e


def main():
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        return 0
    try:
        c = connect()
    except Exception as ex:
        print("[X5 连接失败] %s: %s" % (type(ex).__name__, ex))
        return 2
    try:
        if a[0] == "--put":
            s = c.open_sftp()
            s.put(a[1], a[2])
            s.close()
            print("[已上传] %s -> %s:%s" % (a[1], HOST, a[2]))
        elif a[0] == "--get":
            s = c.open_sftp()
            s.get(a[1], a[2])
            s.close()
            print("[已下载] %s:%s -> %s" % (HOST, a[1], a[2]))
        else:
            rc, o, e = run(c, " ".join(a))
            sys.stdout.write(o)
            if e.strip():
                sys.stderr.write("[stderr] " + e)
            print("[exit %d]" % rc)
            return 0 if rc == 0 else 1
    finally:
        c.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
