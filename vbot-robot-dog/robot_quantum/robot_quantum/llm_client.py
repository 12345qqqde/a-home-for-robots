"""OpenDev LLM 客户端。

关键坑（实测）：
  网关会**拦截 Python 默认 User-Agent**（`Python-urllib/3.x`）返回 403，
  但任何其他 UA（Mozilla/5.0、curl/x.x、自定义）都放行。
  所以所有请求必须显式设置 User-Agent。

  另一条历史经验：本机 urllib 直连曾被安全软件中止（WinError 10053），
  curl.exe 走系统代理栈能通。所以优先 urllib，失败时自动退回 curl。

端点（从官方指南截图确认）：
  OpenAI 兼容：https://api.openai-next.com/v1
  Anthropic 原生：https://api.openai-next.com

用法：
    from robot_quantum.llm_client import LLMClient
    c = LLMClient()                       # 读 OPENDEV_KEY 或 METIS_LLM_KEY
    print(c.chat("你好"))
    print(c.chat("写个函数", model="gpt-6.2-sol"))
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

DEFAULT_BASE = "https://api.openai-next.com/v1"
DEFAULT_MODEL = "gpt-6.1-sol"
# 网关拦 Python-urllib 的 UA，必须用别的
DEFAULT_UA = "roborsi/1.0 (+https://github.com/nssmd/RoboRSI)"

# 截图里给出的可用模型
KNOWN_MODELS = ("gpt-6.2-sol", "gpt-6.1-sol", "gpt-6-astra", "claude-opus-5-5")


@dataclass
class LLMConfig:
    api_key: str = ""
    base_url: str = DEFAULT_BASE
    model: str = DEFAULT_MODEL
    timeout: float = 120.0
    max_tokens: int = 2048
    temperature: float = 0.7


@dataclass
class LLMResponse:
    content: str
    model: str
    usage: Dict[str, Any] = field(default_factory=dict)
    elapsed_s: float = 0.0
    raw: Dict = field(default_factory=dict)

    def __str__(self) -> str:
        return self.content


class LLMClient:
    """OpenDev LLM 客户端。"""

    def __init__(self, config: Optional[LLMConfig] = None, api_key: Optional[str] = None) -> None:
        cfg = config or LLMConfig()
        cfg.api_key = api_key or cfg.api_key or os.environ.get("OPENDEV_KEY", "") \
            or os.environ.get("OPENAI_API_KEY", "") or os.environ.get("METIS_LLM_KEY", "")
        self.config = cfg

    @property
    def available(self) -> bool:
        return bool(self.config.api_key)

    # ------------------------------------------------------------------ 核心

    def _post(self, path: str, payload: Dict) -> Dict:
        """发 POST。优先 urllib（带正常 UA），失败退回 curl。"""
        if not self.available:
            raise RuntimeError(
                "未设置 OPENDEV_KEY。到 https://credits.openai-next.com/ 注册，"
                "在 https://api.openai-next.com/console/token 生成 key。"
            )

        url = self.config.base_url.rstrip("/") + path
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
            # 关键：不能用 Python 默认 UA，网关会 403
            "User-Agent": DEFAULT_UA,
            "Accept": "application/json",
        }

        # ---- 优先 urllib ----
        try:
            import ssl
            import urllib.error
            import urllib.request

            ctx = ssl.create_default_context()
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=self.config.timeout, context=ctx) as resp:
                out = resp.read().decode("utf-8", "replace")
            return json.loads(out)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:400]
            if e.code in (401, 403, 429):
                raise RuntimeError(f"LLM HTTP {e.code}: {body}") from e
            # 其他错误码也直接报，不再退回 curl
            raise RuntimeError(f"LLM HTTP {e.code}: {body}") from e
        except (urllib.error.URLError, TimeoutError, OSError):
            pass   # 网络层失败，试 curl

        # ---- 退回 curl ----
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)
            body_path = fh.name
        try:
            cmd = [
                "curl", "-s", "-m", str(int(self.config.timeout)),
                "-X", "POST", url,
                "-H", f"Authorization: Bearer {self.config.api_key}",
                "-H", "Content-Type: application/json",
                "-H", f"User-Agent: {DEFAULT_UA}",
                "-d", f"@{body_path}",
            ]
            r = subprocess.run(cmd, capture_output=True, text=True,
                               timeout=self.config.timeout + 10)
            out = r.stdout.strip()
            if not out:
                raise RuntimeError(f"curl 无输出: {r.stderr[:300]}")
            return json.loads(out)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"响应不是 JSON: {out[:400]}") from e
        finally:
            try:
                os.unlink(body_path)
            except OSError:
                pass

    # 兼容旧调用
    _curl = _post

    def chat(
        self,
        prompt: str,
        model: Optional[str] = None,
        system: Optional[str] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
    ) -> LLMResponse:
        """单轮对话。"""
        messages: List[Dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": model or self.config.model,
            "messages": messages,
            "max_tokens": max_tokens or self.config.max_tokens,
        }
        t = temperature if temperature is not None else self.config.temperature
        if t is not None:
            payload["temperature"] = t

        t0 = time.perf_counter()
        res = self._post("/chat/completions", payload)
        elapsed = time.perf_counter() - t0

        if "error" in res:
            raise RuntimeError(f"LLM 报错: {res['error']}")

        choice = (res.get("choices") or [{}])[0]
        content = (choice.get("message") or {}).get("content", "")
        return LLMResponse(
            content=content,
            model=res.get("model", payload["model"]),
            usage=res.get("usage", {}),
            elapsed_s=elapsed,
            raw=res,
        )

    def chat_messages(
        self, messages: List[Dict[str, str]], model: Optional[str] = None, **kw
    ) -> LLMResponse:
        """多轮对话。"""
        payload = {
            "model": model or self.config.model,
            "messages": messages,
            "max_tokens": kw.get("max_tokens", self.config.max_tokens),
        }
        t0 = time.perf_counter()
        res = self._post("/chat/completions", payload)
        if "error" in res:
            raise RuntimeError(f"LLM 报错: {res['error']}")
        choice = (res.get("choices") or [{}])[0]
        return LLMResponse(
            content=(choice.get("message") or {}).get("content", ""),
            model=res.get("model", payload["model"]),
            usage=res.get("usage", {}),
            elapsed_s=time.perf_counter() - t0,
            raw=res,
        )

    def models(self) -> List[str]:
        """查可用模型列表。"""
        url = self.config.base_url.rstrip("/") + "/models"
        cmd = ["curl.exe", "-s", "-m", "30", url,
               "-H", f"Authorization: Bearer {self.config.api_key}"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=40)
        try:
            d = json.loads(r.stdout)
            return [m.get("id", "") for m in d.get("data", [])]
        except (json.JSONDecodeError, AttributeError):
            return []


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description="OpenDev LLM 测试")
    ap.add_argument("prompt", nargs="?", default="只回复两个字: OK")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--list", action="store_true", help="列可用模型")
    args = ap.parse_args()

    c = LLMClient()
    if not c.available:
        print("未设置 OPENDEV_KEY", file=__import__("sys").stderr)
        return 2

    if args.list:
        ms = c.models()
        print(f"可用模型 {len(ms)} 个:")
        for m in ms[:40]:
            print(" ", m)
        return 0

    r = c.chat(args.prompt, model=args.model)
    print(f"[{r.model}] {r.elapsed_s:.1f}s  tokens={r.usage.get('total_tokens','?')}")
    print(r.content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
