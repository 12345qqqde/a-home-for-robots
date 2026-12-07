import io
p = r"D:\视觉抓取\inspect\server.py"
s = io.open(p, encoding="utf-8").read()
s = s.replace("""        self.end_headers()
        self.wfile.write(body)
""", """        self.end_headers()
        try:
            self.wfile.write(body)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass
""")
s = s.replace("""class Handler(BaseHTTPRequestHandler):
    server_version = "vbot-inspect/1.0"
""", """class Handler(BaseHTTPRequestHandler):
    server_version = "vbot-inspect/1.0"

    def handle_one_request(self):
        try:
            BaseHTTPRequestHandler.handle_one_request(self)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass
""")
io.open(p, "w", encoding="utf-8").write(s)
print("robustness patched")
