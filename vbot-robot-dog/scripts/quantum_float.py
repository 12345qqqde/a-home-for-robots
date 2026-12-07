#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""量子算力悬浮窗：独立浏览器窗口 + 始终置顶 + 可拖动。

用法：
    py -3 scripts/quantum_float.py                 # 默认 430x760，右上角，置顶
    py -3 scripts/quantum_float.py --size 520x860 --pos 60,60
    py -3 scripts/quantum_float.py --no-topmost    # 不置顶（普通窗口）
    py -3 scripts/quantum_float.py --url http://127.0.0.1:8911/flow

原理：Edge/Chrome 的 --app 模式开一个无标签页的独立窗口（独立 user-data-dir，
不影响你正在用的浏览器），再用 Win32 SetWindowPos(HWND_TOPMOST) 把它钉在最上层。
窗口标题栏就是页面的 header（CSS cursor:move），可直接拖着走。
"""
import argparse
import ctypes
import os
import subprocess
import sys
import time
import urllib.request
from ctypes import wintypes

BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]
TITLE = "量子算力"
u32 = ctypes.windll.user32


def find_hwnd(substr):
    res = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, lp):
        if not u32.IsWindowVisible(hwnd):
            return True
        n = u32.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            u32.GetWindowTextW(hwnd, buf, n + 1)
            if substr in buf.value:
                res.append((hwnd, buf.value))
        return True

    u32.EnumWindows(cb, 0)
    return res


def set_topmost(hwnd, on=True):
    HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
    SWP_NOMOVE, SWP_NOSIZE, SWP_NOACTIVATE = 0x0002, 0x0001, 0x0010
    return u32.SetWindowPos(hwnd, HWND_TOPMOST if on else HWND_NOTOPMOST,
                            0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)


def move(hwnd, x, y, w, h):
    SWP_NOZORDER, SWP_NOACTIVATE = 0x0004, 0x0010
    return u32.SetWindowPos(hwnd, 0, x, y, w, h, SWP_NOZORDER | SWP_NOACTIVATE)


def alive(url, t=3):
    try:
        urllib.request.urlopen(url + "/api/health", timeout=t).read()
        return True
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8911/flow")
    ap.add_argument("--size", default="430x760")
    ap.add_argument("--pos", default="")
    ap.add_argument("--no-topmost", action="store_true")
    ap.add_argument("--browser", default="")
    ap.add_argument("--wait", type=float, default=25.0, help="等窗口出现的秒数")
    a = ap.parse_args()

    base = a.url.rsplit("/", 1)[0]
    if not alive(base):
        print("[float] 服务 %s 未就绪，先启动 quantum_api.py" % base, flush=True)
        return 2

    w, h = (int(v) for v in a.size.lower().split("x"))
    if a.pos:
        x, y = (int(v) for v in a.pos.split(","))
    else:
        sw = u32.GetSystemMetrics(0)
        x, y = max(0, sw - w - 24), 60

    exe = a.browser or next((p for p in BROWSERS if os.path.exists(p)), "")
    if not exe:
        print("[float] 找不到 Edge/Chrome", flush=True)
        return 3

    profile = os.path.join(os.environ.get("TEMP", "."), "quantum_float_profile")
    cmd = [exe, "--app=" + a.url, "--window-size=%d,%d" % (w, h),
           "--window-position=%d,%d" % (x, y), "--user-data-dir=" + profile,
           "--no-first-run", "--no-default-browser-check", "--disable-features=Translate"]
    print("[float] 启动 %s" % os.path.basename(exe), flush=True)
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    hwnd = None
    t0 = time.time()
    while time.time() - t0 < a.wait:
        hits = find_hwnd(TITLE)
        if hits:
            hwnd = hits[0][0]
            print("[float] 窗口 hwnd=%s title=%s" % (hwnd, hits[0][1]), flush=True)
            break
        time.sleep(0.4)
    if not hwnd:
        print("[float] 没找到窗口（标题含「%s」）；浏览器可能已开但标题不同" % TITLE, flush=True)
        return 4

    move(hwnd, x, y, w, h)
    if not a.no_topmost:
        set_topmost(hwnd, True)
        print("[float] 已置顶 %dx%d @(%d,%d) —— 拖标题栏可移动，Ctrl+C 退出（窗口保留）"
              % (w, h, x, y), flush=True)
        try:
            while True:
                time.sleep(3)
                if not u32.IsWindow(hwnd):
                    print("[float] 窗口已关闭", flush=True)
                    break
                set_topmost(hwnd, True)   # 被别的置顶窗抢走时钉回来
        except KeyboardInterrupt:
            set_topmost(hwnd, False)
            print("[float] 取消置顶，窗口保留", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
