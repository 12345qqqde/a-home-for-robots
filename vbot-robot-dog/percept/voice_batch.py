# -*- coding: utf-8 -*-
"""批量语音链路：狗端录音(3s) -> scp 取回 -> Windows SAPI 识别 -> 命令执行。

绕开 ssh 实时音频流的带宽瓶颈（狗→本机仅 ~5-30KB/s）。每轮约 6-9 秒。
日志: D:\\视觉抓取\\percept\\voice_batch.log
"""
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PS1 = os.path.join(ROOT, "scripts", "asr_sapi.ps1")
REC_WAV = os.path.join(ROOT, "_mic.wav")
LOG = os.path.join(HERE, "voice_batch.log")
SSH = ["ssh", "-o", "ConnectTimeout=6", "dog"]
SCP = ["scp", "-o", "ConnectTimeout=6"]
CHAT_URL = "http://127.0.0.1:8767/api/chat"

STOP = ["停下", "停止", "急停", "别动", "不要动", "站住", "别走", "停"]
WAKES = ["你好小狗", "小狗", "嘿小狗", "你好机器狗"]


def log(s):
    line = time.strftime("%H:%M:%S ") + s
    print(line, flush=True)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def sh(args, timeout=40):
    try:
        return subprocess.run(args, capture_output=True, timeout=timeout)
    except Exception as e:  # noqa: BLE001
        log("cmd err %s: %s" % (args[:2], e))
        return None


def record(secs=3):
    r = sh(SSH + ["python3 /tmp/_rec.py 8768 %d /tmp/mic.wav" % secs], timeout=30)
    if r is None or r.returncode != 0:
        return False
    r = sh(SCP + ["dog:/tmp/mic.wav", REC_WAV], timeout=30)
    return r is not None and r.returncode == 0


def asr():
    env = dict(os.environ)
    env["ASR_WAV"] = REC_WAV
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-File", PS1],
                           capture_output=True, timeout=20, env=env)
    except Exception as e:  # noqa: BLE001
        log("asr err " + str(e))
        return None
    out = (r.stdout or b"").decode("utf-8", "replace").strip()
    for line in out.splitlines():
        m = re.search(r"ASR\|\|(.*?)\|\|([0-9.]+)", line)
        if m:
            return m.group(1).strip(), float(m.group(2))
    return None


def decide(text, conf):
    """停止词免唤醒；其余需唤醒词，或高置信度的明确口令（含口语变体）。"""
    t = text or ""
    for w in WAKES:
        t = t.replace(w, " ")
    t = re.sub(r"[\s，。！？,.!?]", "", t)
    if not t:
        return None
    if any(s in t for s in STOP) and conf >= 0.55:
        return "停下"
    # 口语变体归一化（用户常说「走/往右/往左/起来」而非标准口令）
    NORM = [("往前走", "前进"), ("向前", "前进"), ("往前", "前进"), ("直走", "前进"),
            ("往后", "后退"), ("向后", "后退"), ("退后", "后退"),
            ("往右", "右转"), ("向右", "右转"), ("朝右", "右转"),
            ("往左", "左转"), ("向左", "左转"), ("朝左", "左转"),
            ("起来", "站起"), ("站立", "站起"), ("站起来", "站起"),
            ("坐下", "趴下"), ("趴", "趴下"), ("躺下", "趴下"),
            ("握手", "打招呼"), ("你好", "打招呼")]
    for a, b in NORM:
        if a in t:
            t = t.replace(a, b)
            break
    if t == "走":
        t = "前进"
    if any(w in (text or "") for w in WAKES):
        return t if conf >= 0.30 else None
    # 归一化后恰好等于一个明确口令 → 低置信也接受（麦克风远/轻时 SAPI conf 偏低但词是对的）
    CMDS = ("站起", "趴下", "左转", "右转", "前进", "后退", "打招呼", "开心",
            "害羞", "状态", "停下", "握手", "左移", "右移")
    if t in CMDS and conf >= 0.20:
        return t
    if conf >= 0.80 and any(k in t for k in CMDS):
        return t
    return None


def chat(text):
    import urllib.request
    body = ('{"text":"' + text.replace("\\", "").replace('"', "") + '"}').encode("utf-8")
    req = urllib.request.Request(CHAT_URL, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.read().decode("utf-8", "replace")[:200]
    except Exception as e:  # noqa: BLE001
        return "chat err " + str(e)[:80]


def main():
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 3.0
    log("voice_batch 启动 每轮 %.1fs" % secs)
    while True:
        t0 = time.time()
        if not record(secs):
            log("录音/取回失败，3s 后重试")
            time.sleep(3)
            continue
        r = asr()
        if r is None:
            log("ASR 无结果")
        else:
            text, conf = r
            log("识别[%s] conf=%.3f" % (text, conf))
            cmd = decide(text, conf)
            if cmd:
                log("  -> 执行: " + cmd)
                log("  <- " + chat(cmd))
        time.sleep(max(0.5, 1.0 - (time.time() - t0) % 1))


if __name__ == "__main__":
    main()
