#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HTTP 形态的 MCP 服务：POST /mcp 收 jsonrpc，GET / 返回物模型描述。

用法：
  cd /home/sunrise/duck_s100
  python3 -m voice_mcp.serve --port 8099 --duck 172.20.10.6
"""

import argparse
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from voice_mcp.server import McpServer
from voice_mcp.thing import ThingManager
from voice_mcp.things_duck import DuckThing


class Handler(BaseHTTPRequestHandler):
    server_version = "s100-voice-mcp/0.1.0"

    def _send(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/health"):
            mgr = self.server.mcp.manager
            self._send(200, {
                "name": "s100-voice-mcp",
                "things": [t.get_descriptor() for t in mgr.things.values()],
            })
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/mcp":
            self._send(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            msg = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send(400, {"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32700, "message": "parse error"}})
            return
        out = self.server.mcp.handle(msg)
        if out is None:
            self.send_response(204)
            self.end_headers()
        else:
            self._send(200, out)

    def log_message(self, fmt, *args):  # 安静模式
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8099)
    ap.add_argument("--duck", default=os.environ.get("DUCK_HOST", "172.20.10.6"))
    args = ap.parse_args()

    mgr = ThingManager.get_instance()
    duck = mgr.add_thing(DuckThing(host=args.duck))
    print("Duck online =", duck._online, flush=True)
    print("tools =", [t["name"] for t in McpServer().list_tools()], flush=True)

    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    srv.mcp = McpServer()
    print("MCP server on http://%s:%d/mcp" % (args.host, args.port), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()