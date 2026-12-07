# -*- coding: utf-8 -*-
"""repair_from_pyc.py —— 用 .pyc 里的字符串常量修复被 cp936 损坏的源码。

原理：PowerShell 5.1 用 ANSI 读 UTF-8 时是**有损**的（info 真的丢了），无法反推。
但 dog_patrol 在 14:37 编译过一份 pyc，里面的字符串常量是完好的原文。
做法：对每一行含 '?' 的源码，
  1) 去掉 '?' 得到 skeleton
  2) 在 pyc 常量里找最匹配的一个，并在其中截一个等长窗口
  3) 用 SequenceMatcher 对齐，把常量里"多出来的片段"按顺序填回 '?' 的位置
"""
import difflib
import marshal
import sys

PYC = "robot_dog/robot_dog/__pycache__/dog_patrol.cpython-310.pyc"


def load_consts(path):
    data = open(path, "rb").read()
    code = marshal.loads(data[16:])
    out = []
    seen = set()

    def walk(co):
        for c in co.co_consts:
            if isinstance(c, str) and len(c) > 1:
                if any("\u4e00" <= ch <= "\u9fff" for ch in c):
                    if c not in seen:
                        seen.add(c)
                        out.append(c)
            elif hasattr(c, "co_consts"):
                walk(c)
        # 模块级/函数级 docstring 也在 co_consts 里，已被覆盖

    walk(code)
    return out


def repair_line(line, consts):
    if "?" not in line:
        return line, 0.0
    skel = line.replace("?", "")
    nq = line.count("?")
    best = (0.0, None, None)          # ratio, window_text, window_start
    for c in consts:
        sm = difflib.SequenceMatcher(None, skel, c, autojunk=False)
        m = sm.find_longest_match(0, len(skel), 0, len(c))
        if m.size < 10:
            continue
        # 以最长匹配块为中心，取一个略长的窗口
        lo = max(0, m.b - (m.a + 8))
        hi = min(len(c), m.b + (len(skel) - m.a) + 8)
        win = c[lo:hi]
        r = difflib.SequenceMatcher(None, skel, win, autojunk=False).ratio()
        if r > best[0]:
            best = (r, win, lo)
    ratio, win, _ = best
    if not win:
        return line, 0.0
    sm = difflib.SequenceMatcher(None, skel, win, autojunk=False)
    extras = [win[j1:j2] for tag, i1, i2, j1, j2 in sm.get_opcodes()
              if tag in ("insert", "replace") and j1 < j2]
    # 只保留"确实多出来的"片段（replace 里 skel 也有部分内容，取净增）
    netto = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "insert":
            netto.append(win[j1:j2])
        elif tag == "replace":
            a, b = skel[i1:i2], win[j1:j2]
            sm2 = difflib.SequenceMatcher(None, a, b, autojunk=False)
            for t2, _, _, k1, k2 in sm2.get_opcodes():
                if t2 in ("insert", "replace") and k1 < k2:
                    netto.append(b[k1:k2])
    netto = [s for s in netto if s]
    if len(netto) != nq:
        return line, ratio
    parts = line.split("?")
    out = parts[0]
    for i, seg in enumerate(netto):
        out += seg + parts[i + 1]
    return out, ratio


def main(path, pyc_path=PYC):
    consts = load_consts(pyc_path)
    print(f"pyc 常量 {len(consts)} 条")
    raw = open(path, "rb").read()
    bom = raw[:3] == b"\xef\xbb\xbf"
    lines = raw.decode("utf-8-sig").splitlines(keepends=True)
    fixed = 0
    left = []
    out = []
    for idx, ln in enumerate(lines, 1):
        nl = "\n" if ln.endswith("\n") else ""
        body = ln.rstrip("\r\n")
        if "?" in body:
            new, ratio = repair_line(body, consts)
            if new != body and ratio > 0.5:
                out.append(new + nl)
                fixed += 1
                continue
            left.append((idx, body, ratio))
        out.append(body + nl)
    txt = "".join(out)
    open(path, "wb").write((b"\xef\xbb\xbf" if bom else b"") + txt.encode("utf-8"))
    print(f"修好 {fixed} 行，仍含问号 {len(left)} 行")
    for idx, body, r in left[:40]:
        print(f"  L{idx} r={r:.2f} {body[:100]}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "robot_dog/robot_dog/dog_patrol.py")
