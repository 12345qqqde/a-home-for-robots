# -*- coding: utf-8 -*-
"""最小 MCP 服务端：initialize / tools/list / tools/call

报文格式对齐 LuwuDynamics/xgoduck_runtime_arduino
python/vendor/luwu_os/apps/voice_chat/mcp_server.py。
tools/list 把 ThingManager 里注册的方法自动导出成工具。
"""

import json

from .thing import ThingManager

SERVER_NAME = "s100-voice-mcp"
SERVER_VERSION = "0.1.0"


class McpServer:
    def __init__(self):
        self.manager = ThingManager.get_instance()

    # ------------------------------------------------------------ tools

    def list_tools(self):
        tools = []
        for thing in self.manager.things.values():
            for name, meta in thing.methods.items():
                props = {}
                required = []
                for p in meta["parameters"]:
                    props[p.name] = {"type": p.value_type,
                                     "description": p.description}
                    if p.required:
                        required.append(p.name)
                tools.append({
                    "name": "%s.%s" % (thing.name, name),
                    "description": "%s。%s" % (thing.description, meta["description"]),
                    "inputSchema": {
                        "type": "object",
                        "properties": props,
                        "required": required,
                    },
                })
        return tools

    def call_tool(self, name, arguments):
        if not name or "." not in name:
            return {"status": "error",
                    "message": "工具名格式应为 Thing.Method: %s" % name}
        thing_name, method = name.split(".", 1)
        return self.manager.invoke({
            "name": thing_name,
            "method": method,
            "properties": arguments or {},
        })

    # ------------------------------------------------------------ jsonrpc

    def handle(self, msg):
        if not isinstance(msg, dict):
            return self._err(None, -32600, "invalid request")
        mid = msg.get("id")
        method = msg.get("method")

        if method == "initialize":
            return self._ok(mid, {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "capabilities": {"tools": {}},
            })
        if method in ("notifications/initialized", "notifications/cancelled"):
            return None
        if method == "tools/list":
            return self._ok(mid, {"tools": self.list_tools()})
        if method == "tools/call":
            params = msg.get("params") or {}
            result = self.call_tool(params.get("name"), params.get("arguments") or {})
            is_error = isinstance(result, dict) and result.get("status") == "error"
            return self._ok(mid, {
                "content": [{"type": "text",
                             "text": json.dumps(result, ensure_ascii=False)}],
                "isError": is_error,
            })
        return self._err(mid, -32601, "method not found: %s" % method)

    @staticmethod
    def _ok(mid, result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    @staticmethod
    def _err(mid, code, message):
        return {"jsonrpc": "2.0", "id": mid,
                "error": {"code": code, "message": message}}