# -*- coding: utf-8 -*-
"""检查/修复 asr_sapi.ps1 与 asr_dictation.ps1 的 UTF-8 BOM，并打印语法检查结果。"""
import subprocess

import sys

for p in [r"D:\视觉抓取\scripts\asr_sapi.ps1", r"D:\视觉抓取\scripts\asr_dictation.ps1"]:
    raw = open(p, "rb").read()
    has = raw[:3] == b"\xef\xbb\xbf"
    print(p, "BOM" if has else "NO-BOM", len(raw), "bytes")
    if not has:
        open(p, "wb").write(b"\xef\xbb\xbf" + raw)
        print("  -> BOM added")
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile($env:PS1_PATH,[ref]$null,[ref]$e); if ($e) { \"PARSE-ERR: \" + $e[0].Message } else { 'PARSE OK' }"],
        env={**__import__("os").environ, "PS1_PATH": p},
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    print("  ", (r.stdout or "").strip()[:160])
