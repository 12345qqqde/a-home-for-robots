# -*- coding: utf-8 -*-
"""fix_mojibake.py —— 还原被 PowerShell 5.1 用 ANSI(GBK) 读后写回造成的双重编码。

原理：当前文件是"原 UTF-8 字节 → 按 GBK 解码成乱码字符 → 再按 UTF-8 编码"的结果。
所以把当前文本按 gbk 编码回去，就得到原始 UTF-8 字节。
"""
import sys

for path in sys.argv[1:]:
    raw = open(path, "rb").read()
    bom = raw[:3] == b"\xef\xbb\xbf"
    txt = raw.decode("utf-8-sig")
    # 乱码特征：出现大量 CJK 扩展区/生僻字且包含 "锛" "鈹" "鏋" 之类
    score = sum(txt.count(c) for c in ("锛", "鈹", "鏋", "瀹", "鐢", "鐨", "涓", "鏄"))
    try:
        fixed = txt.encode("gbk")
    except UnicodeEncodeError as e:
        print(f"{path}: 无法用 gbk 回编（{e}），跳过")
        continue
    try:
        good = fixed.decode("utf-8")
    except UnicodeDecodeError as e:
        print(f"{path}: 回编后不是合法 UTF-8（{e}），跳过")
        continue
    out_score = sum(good.count(c) for c in ("架构", "决策", "机器狗", "雷达", "位姿", "安全"))
    print(f"{path}: 乱码特征 {score} → 修复后关键词 {out_score}")
    if out_score == 0:
        print(f"{path}: 修复结果不像正常中文，跳过以免二次损坏")
        continue
    open(path, "wb").write((b"\xef\xbb\xbf" if bom else b"") + good.encode("utf-8"))
    print(f"{path}: 已修复，{len(good.splitlines())} 行")
