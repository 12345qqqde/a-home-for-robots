#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 骨架自检：initialize -> tools/list -> Duck.GetStatus -> Duck.Sit -> GetStatus"""

import json

from voice_mcp.server import McpServer
from voice_mcp.thing import ThingManager
from voice_mcp.things_duck import DuckThing

mgr = ThingManager.get_instance()
duck = mgr.add_thing(DuckThing())
srv = McpServer()


def call(method, params=None, mid=1):
    msg = {"jsonrpc": "2.0", "id": mid, "method": method}
    if params is not None:
        msg["params"] = params
    out = srv.handle(msg)
    print(">>>", method)
    print(json.dumps(out, ensure_ascii=False)[:1000])
    return out


call("initialize")
tools = call("tools/list")["result"]["tools"]
print("tools =", [t["name"] for t in tools])
call("tools/call", {"name": "Duck.GetStatus", "arguments": {}}, mid=2)
call("tools/call", {"name": "Duck.Sit", "arguments": {}}, mid=3)
call("tools/call", {"name": "Duck.GetStatus", "arguments": {}}, mid=4)
print("done")