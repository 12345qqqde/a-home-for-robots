# -*- coding: utf-8 -*-
"""restore_cp936.py —— 还原"UTF-8 字节被按 Windows cp936(GBK) 解码后写回"的文件。

以前用 PowerShell 5.1 的 Get-Content/Set-Content 改 UTF-8 中文文件会触发这个损坏。
Windows 的 cp936 把 GBK 用户自定义区映射到 PUA(U+E000..)，Python 的 gbk 不做这个映射，
但 gb18030 codec 覆盖了全部码位，所以用它反查字节。
"""
import sys

REV = {}
for _b1 in range(0x80, 0x100):
    for _b2 in range(0x40, 0x100):
        _bs = bytes([_b1, _b2])
        try:
            _ch = _bs.decode("gb18030")
        except Exception:
            continue
        REV.setdefault(_ch, _bs)
REV[chr(0x20AC)] = b"\x80"          # cp936 单字节 0x80 = €

PROBE = ("架构", "决策", "机器狗", "雷达", "位姿", "安全", "巡逻", "地图", "门", "观测")


def restore(path, write=True):
    raw = open(path, "rb").read()
    bom = raw[:3] == b"\xef\xbb\xbf"
    txt = raw.decode("utf-8-sig")
    out = bytearray()
    unknown = []
    for ch in txt:
        o = ord(ch)
        if o < 0x80:
            out.append(o)
        elif ch in REV:
            out += REV[ch]
        else:
            unknown.append(ch)
            out += b"?"
    try:
        good = out.decode("utf-8")
    except UnicodeDecodeError as e:
        print(f"{path}: 拼回的字节不是合法 UTF-8（{e}）——无法还原")
        if unknown:
            print(f"   未知字符 {len(unknown)} 个，样例 {[hex(ord(c)) for c in unknown[:8]]}")
        return False
    score = sum(good.count(w) for w in PROBE)
    print(f"{path}: 关键词命中 {score}，未知字符 {len(unknown)}，{len(good.splitlines())} 行")
    if score == 0:
        print(f"{path}: 还原结果不像正常中文，放弃以免二次损坏")
        return False
    if write:
        open(path, "wb").write((b"\xef\xbb\xbf" if bom else b"") + good.encode("utf-8"))
        print(f"{path}: 已还原")
    return True


if __name__ == "__main__":
    for p in sys.argv[1:]:
        restore(p)
