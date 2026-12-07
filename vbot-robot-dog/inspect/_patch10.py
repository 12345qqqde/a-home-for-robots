import io
p = r"D:\视觉抓取\inspect\server.py"
s = io.open(p, encoding="utf-8").read()
s = s.replace("""            ln = int(self.headers.get("Content-Length") or 0)
            if ln:
                self.rfile.read(ln)""",
"""            ln = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(ln) if ln else b"{}" """)
s = s.replace("""                DIAG["payload"] = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 2)) or b"{}")""",
"""                try:
                    DIAG["payload"] = json.loads(body or b"{}")
                except Exception:
                    DIAG["payload"] = {"raw": str(body)[:500]}""")
io.open(p, "w", encoding="utf-8").write(s)
print("post body fix")
