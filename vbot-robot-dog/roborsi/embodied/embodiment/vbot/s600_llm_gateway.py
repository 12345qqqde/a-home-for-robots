"""S600 上的 LLM 加速网关（stdlib，零依赖，直接 python3 跑）。

为什么放 S600：
  机械狗 8 核 + 无 GPU，每步运动都等远端 LLM 会拖到 3-8 秒。
  S600 有 18 核，可以：
    1) 把重复/相似的规划请求**命中缓存**直接返回（毫秒级）
    2) 常规中文指令用**本地意图解析**，完全不联网
    3) 只有真正需要推理时才转发上游（远端 OpenDev 或本地 llama-server）
    4) 多个客户端共享缓存

接口：OpenAI 兼容 POST /v1/chat/completions
     GET /health   GET /stats   POST /cache/clear

路由优先级（可用性自动降级）：
  本地意图解析 → 命中即返回（intent 模式，0 网络）
  缓存命中 → 返回（cache 模式）
  上游（local_endpoint → upstream）→ 转发并写缓存
  上游不可用 → 返回 503 + 明确原因（调用方走 offline 兜底）

启动：
  python3 s600_llm_gateway.py --port 8080 \
      --upstream https://api.openai-next.com/v1 \
      --upstream-key "$OPENDEV_KEY"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple

UA = "roborsi-gateway/1.0"
CACHE_TTL = 1800.0
CACHE_MAX = 512


# ==================== 本地意图解析（不走网络）====================
# 只处理高频、语义明确的指令；判不准就返回 None 交给上游
_EMOTION_WORDS = [
    (r"开心|高兴|快乐", 19), (r"享受|舒服", 118), (r"摸摸|拍头", 126),
    (r"惊讶|吃惊", 13), (r"生气|不满", 100), (r"害羞", 86),
    (r"撒.{0,2}娇|卖萌|可爱|萌一下", 118),
]
_NUM = r"(-?[0-9]+(?:\.[0-9]+)?)"

# 长度单位 → 米
_LEN_UNITS = [(r"厘米|公分|cm|CM", 0.01), (r"毫米|mm|MM", 0.001),
              (r"米|m|M", 1.0)]


def _to_meters(value: float, unit: str) -> float:
    u = (unit or "").strip()
    for pat, k in _LEN_UNITS:
        if re.fullmatch(pat, u):
            return value * k
    # 没写单位：>2 视为厘米（人不会说"走 20 米"来微调），否则按米
    return value * (0.01 if abs(value) > 2 else 1.0)


def _to_radians(value: float, unit: str) -> float:
    u = (unit or "").strip()
    if re.search(r"度|°|deg", u):
        return math.radians(value)
    if re.fullmatch(r"弧度|rad", u):
        return value
    # 没写单位：>6.3 只能是角度（360°=6.28rad 上限）
    return math.radians(value) if abs(value) > 6.3 else value


def parse_intent(text: str) -> Optional[Dict[str, Any]]:
    """把中文指令解析成一次工具调用（或直接回答），失败返回 None。

    返回 {"tool":..., "args":{...}} 或 {"reply": "..."} 或 None。
    单位换算：
      长度 米/厘米/毫米，无单位时 >2 视为厘米
      角度 度/°，无单位时 >6.3 视为度
    """
    t = (text or "").strip()
    if not t:
        return None

    # --- 激光雷达导航（带坐标的目标）---
    mxy = re.search(rf"[xX]\s*[=:：]\s*{_NUM}.*?[yY]\s*[=:：]\s*{_NUM}", t)
    if mxy:
        return {"tool": "navigate_to",
                "args": {"x": float(mxy.group(1)), "y": float(mxy.group(2)),
                         "world": True, "replans": 3}}
    mp = re.search(rf"(?:去|到|走到|导航到)\s*[\(（]\s*{_NUM}\s*[,，]\s*{_NUM}\s*[\)）]", t)
    if mp:
        return {"tool": "navigate_to",
                "args": {"x": float(mp.group(1)), "y": float(mp.group(2)),
                         "world": True, "replans": 3}}

    # --- 只读查询 ---
    if re.search(r"(看|检查|观察|扫).*(周围|四周|环境|情况)", t) \
            or re.fullmatch(r"看?(周围|四周|环境)?", t) \
            or re.search(r"(周围|四周|环境).*(能走|能不能走|安全|通不通)", t) \
            or re.fullmatch(r"(你)?(现在)?(能|可以).{0,4}(走|动)(吗)?", t):
        return {"tool": "look", "args": {}}
    if re.search(r"(电量|电池|多少电|还有多少电)", t):
        return {"tool": "get_pose", "args": {}}
    if re.search(r"(记得|去过|走过|以前|记忆|回忆|查一下记忆)", t):
        m = re.search(rf"(?:x|X)\s*[=:：]\s*{_NUM}.*?(?:y|Y)\s*[=:：]\s*{_NUM}", t)
        args: Dict[str, Any] = {"n": 10}
        if m:
            args["near"] = [float(m.group(1)), float(m.group(2))]
        return {"tool": "recall", "args": args}
    if re.search(r"(环境|周围|雷达).*(变化|变了)", t):
        return {"tool": "recall", "args": {"changes": True}}
    if re.search(r"(哪里|哪儿).*(最窄|最挤|最危险)", t):
        return {"tool": "recall", "args": {"narrow": 3}}
    if re.search(r"(画面|照片|图|镜头).*(变化|变了|有人动|动了)", t) \
            or re.search(r"(对比|比对).*(画面|前后)", t):
        return {"tool": "scene_change", "args": {"wait_s": 2.0}}

    # --- 交互 ---
    for pat, eid in _EMOTION_WORDS:
        if re.search(pat, t):
            return {"tool": "emotion", "args": {"emotion_id": eid}}
    if re.search(r"^(站起|站起来|起立)", t):
        return {"tool": "stand", "args": {"to": "stand"}}
    if re.search(r"^(趴下|卧倒|休息一下)", t):
        return {"tool": "stand", "args": {"to": "lie"}}
    if re.search(r"^(停|停止|别动|停下|停止移动)", t):
        return {"tool": "stop", "args": {}}

    # --- 运动（先把单位解析对，再交给安全层）---
    m = re.search(rf"(?:前进|向前|往前|往前走?|移动)[^0-9-]*{_NUM}\s*(厘米|公分|cm|CM|毫米|mm|MM|米|m|M)?", t)
    if m:
        d = _to_meters(float(m.group(1)), m.group(2) or "")
        return {"tool": "navigate", "args": {"dx": round(d, 3), "dy": 0.0}}
    m = re.search(rf"(?:后退|倒退|往后|向后)[^0-9-]*{_NUM}\s*(厘米|公分|cm|CM|毫米|mm|MM|米|m|M)?", t)
    if m:
        d = _to_meters(abs(float(m.group(1))), m.group(2) or "")
        return {"tool": "navigate", "args": {"dx": round(-d, 3), "dy": 0.0}}
    m = re.search(rf"左(?:移|平移|挪)[^0-9-]*{_NUM}\s*(厘米|公分|cm|CM|毫米|mm|MM|米|m|M)?", t)
    if m:
        return {"tool": "navigate", "args": {"dx": 0.0,
                                             "dy": round(_to_meters(float(m.group(1)), m.group(2) or ""), 3)}}
    m = re.search(rf"右(?:移|平移|挪)[^0-9-]*{_NUM}\s*(厘米|公分|cm|CM|毫米|mm|MM|米|m|M)?", t)
    if m:
        return {"tool": "navigate", "args": {"dx": 0.0,
                                             "dy": round(-_to_meters(abs(float(m.group(1))), m.group(2) or ""), 3)}}
    m = re.search(rf"(?:左转|向左转)[^0-9-]*{_NUM}\s*(度|°|deg|弧度|rad)?", t)
    if m:
        return {"tool": "turn", "args": {"angle_rad": round(_to_radians(abs(float(m.group(1))), m.group(2) or ""), 3)}}
    m = re.search(rf"(?:右转|向右转)[^0-9-]*{_NUM}\s*(度|°|deg|弧度|rad)?", t)
    if m:
        return {"tool": "turn", "args": {"angle_rad": round(-_to_radians(abs(float(m.group(1))), m.group(2) or ""), 3)}}

    # --- 记忆/收尾 ---
    if re.search(r"(回去|原路返回|返回起点|回到起点|回来)", t):
        return {"tool": "backtrack", "args": {"max_steps": 4}}
    if re.search(r"(巡检|巡逻|绕一圈|转一圈)", t):
        return {"tool": "look", "args": {}}
    if re.search(r"(说|讲|告诉).*(什么|一句|句话)", t) and len(t) <= 40:
        return {"tool": "speak", "args": {"text": t}}

    return None


# ==================== 缓存 ====================
class ReplyCache:
    def __init__(self, ttl: float = CACHE_TTL, cap: int = CACHE_MAX) -> None:
        self.ttl = ttl
        self.cap = cap
        self._d: Dict[str, Tuple[float, str]] = {}
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key(model: str, messages: List[Dict]) -> str:
        h = hashlib.sha256()
        h.update(model.encode())
        for m in messages:
            h.update((m.get("role", "") + "\x00" + str(m.get("content", ""))).encode())
        return h.hexdigest()

    def get(self, k: str) -> Optional[str]:
        now = time.time()
        with self._lock:
            v = self._d.get(k)
            if not v:
                self.misses += 1
                return None
            ts, reply = v
            if now - ts > self.ttl:
                self._d.pop(k, None)
                self.misses += 1
                return None
            self.hits += 1
            return reply

    def put(self, k: str, reply: str) -> None:
        with self._lock:
            if len(self._d) >= self.cap:
                oldest = min(self._d.items(), key=lambda kv: kv[1][0])[0]
                self._d.pop(oldest, None)
            self._d[k] = (time.time(), reply)

    def clear(self) -> None:
        with self._lock:
            self._d.clear()

    def stats(self) -> Dict:
        with self._lock:
            return {"entries": len(self._d), "hits": self.hits,
                    "misses": self.misses, "ttl_s": self.ttl}


CACHE = ReplyCache()


# ==================== 上游转发 ====================
class Upstream:
    def __init__(self, endpoints: List[Tuple[str, str]]) -> None:
        self.endpoints = [(u.rstrip("/"), k) for u, k in endpoints if u]
        self.last_ok: Optional[str] = None
        self.fails = 0

    def chat(self, payload: Dict, timeout: float = 60.0) -> Tuple[Optional[Dict], str]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        ctx = ssl.create_default_context()
        last_err = "no endpoint"
        for url, key in self.endpoints:
            req = urllib.request.Request(
                f"{url}/chat/completions", data=body, method="POST",
                headers={"Authorization": f"Bearer {key}",
                         "Content-Type": "application/json",
                         "User-Agent": UA,
                         "Accept": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                    d = json.loads(r.read().decode("utf-8", "replace"))
                self.last_ok = url
                self.fails = 0
                return d, ""
            except urllib.error.HTTPError as e:
                last_err = f"{url} HTTP {e.code}"
            except Exception as e:
                last_err = f"{url} {type(e).__name__}"
                self.fails += 1
        return None, last_err


# ==================== HTTP 服务 ====================
class Handler(BaseHTTPRequestHandler):
    upstream: Optional[Upstream] = None
    started = time.time()

    def log_message(self, fmt, *a):  # 静音
        pass

    def _send(self, code: int, obj: Dict) -> None:
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/health"):
            ups = []
            if self.upstream:
                ups = [u for u, _ in self.upstream.endpoints]
            self._send(200, {"ok": True, "uptime_s": round(time.time() - self.started, 1),
                             "upstreams": ups, "last_ok": self.upstream.last_ok if self.upstream else None,
                             "cache": CACHE.stats()})
            return
        if self.path.startswith("/stats"):
            self._send(200, {"cache": CACHE.stats(),
                             "last_ok": self.upstream.last_ok if self.upstream else None})
            return
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path.startswith("/cache/clear"):
            CACHE.clear()
            self._send(200, {"ok": True, "cleared": True})
            return
        if not self.path.startswith("/v1/chat/completions"):
            self._send(404, {"error": "not found"})
            return

        try:
            n = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception as e:
            self._send(400, {"error": f"bad json: {e}"})
            return

        model = payload.get("model", "gpt-6.1-sol")
        messages = payload.get("messages", [])
        # 取最后一条 user 内容做意图解析
        last_user = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                last_user = str(m.get("content", ""))
                break

        route = "upstream"
        reply: Optional[str] = None

        # ---- 1. 本地意图解析（最快，0 网络）----
        intent = parse_intent(last_user)
        if intent is not None:
            reply = json.dumps(intent, ensure_ascii=False)
            route = "intent"

        # ---- 2. 缓存 ----
        if reply is None:
            k = ReplyCache.key(model, messages)
            hit = CACHE.get(k)
            if hit is not None:
                reply = hit
                route = "cache"

        # ---- 3. 上游 ----
        if reply is None:
            if self.upstream is None or not self.upstream.endpoints:
                self._send(503, {"error": "no upstream and no intent match",
                                 "route": "unavailable"})
                return
            d, err = self.upstream.chat(payload)
            if d is None:
                self._send(503, {"error": f"upstream unavailable: {err}",
                                 "route": "unavailable"})
                return
            try:
                reply = d["choices"][0]["message"]["content"]
            except (KeyError, IndexError):
                self._send(502, {"error": "bad upstream response"})
                return
            CACHE.put(ReplyCache.key(model, messages), reply)
            route = "upstream"

        # 包成 OpenAI 兼容响应
        self._send(200, {
            "id": f"gw-{int(time.time()*1000)}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": model,
            "choices": [{"index": 0,
                         "message": {"role": "assistant", "content": reply},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            "gateway": {"route": route},
        })


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--upstream", default=os.environ.get("LLM_UPSTREAM", ""))
    ap.add_argument("--upstream-key", default=os.environ.get("OPENDEV_KEY", ""))
    ap.add_argument("--local-endpoint", default=os.environ.get("LLM_LOCAL", ""),
                    help="本地模型端点，如 http://127.0.0.1:8090/v1（优先于上游）")
    args = ap.parse_args()

    eps: List[Tuple[str, str]] = []
    if args.local_endpoint:
        eps.append((args.local_endpoint, "local"))
    if args.upstream:
        eps.append((args.upstream, args.upstream_key))

    Handler.upstream = Upstream(eps) if eps else None
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"[gateway] listening {args.host}:{args.port}")
    print(f"[gateway] upstreams: {[u for u, _ in eps] or '无（仅本地意图+缓存）'}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
