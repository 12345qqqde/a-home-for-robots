"""L2 语义大脑（笔记本侧，:8771）—— 只选目标，绝不控每一脚。

分层契约（用户定的，不可违背）：
  L0 反射 20Hz  在狗进程内，直读雷达，硬闸否决一切
  L1 探索 5Hz   在狗进程内，选扇区、出速度
  L2 语义 0.1Hz 在这里，只回答「下一步该去哪块地方」，输出一个 map 系目标点
  L2 断网 / 超时 / 返回垃圾 → L1 照常自主探索，狗不会停摆。

端点：
  GET  /api/brain          三层状态 + 最近决策 + GPT 延迟
  POST /api/say {"text"}   自然语言指令（前端文字框 / 语音识别都打这里）
  POST /api/brain/start    开始语义巡逻
  POST /api/brain/stop     停止（同时停狗上的 L1）
  POST /api/brain/nogpt    {"on":true} 强制断网模式（验收用）
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DOG = os.environ.get("DOG_URL", "http://127.0.0.1:8766")
LLM_KEY = os.environ.get("OPENDEV_KEY", "")
LLM_BASE = os.environ.get("LLM_ENDPOINT", "https://api.openai-next.com/v1")
LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-6-astra")
CURL = "curl.exe" if os.name == "nt" else "curl"
PORT = int(os.environ.get("L2_PORT", "8771"))
PERIOD = float(os.environ.get("L2_PERIOD", "8.0"))   # 0.125 Hz
SELF_R = 0.52

ST = {
    "running": False, "no_gpt": os.environ.get("L2_NO_GPT") == "1",
    "decisions": [], "last": None, "err": "", "gpt_ms": [],
    "directive": None, "directive_raw": "", "ticks": 0,
    "fallbacks": 0, "started": 0.0, "dog": None, "goal_sent": None,
}
LOCK = threading.RLock()


def log(*a):
    print("[l2 %s]" % time.strftime("%H:%M:%S"), *a, flush=True)


def dget(p, t=8):
    return json.loads(urllib.request.urlopen(DOG + p, timeout=t).read())


def dpost(p, o=None, t=12):
    r = urllib.request.Request(DOG + p, data=json.dumps(o or {}).encode(),
                               headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=t).read())


def chat(body, timeout=45, tries=2):
    body.setdefault("reasoning_effort", "low")
    tmp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_l2_req.json")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(body, fh, ensure_ascii=False)
    last = None
    for k in range(tries):
        t0 = time.time()
        r = subprocess.run(
            [CURL, "-s", "-m", str(timeout), "--connect-timeout", "12",
             "-H", "Content-Type: application/json",
             "-H", "Authorization: Bearer %s" % LLM_KEY,
             "--data-binary", "@%s" % tmp,
             LLM_BASE.rstrip("/") + "/chat/completions"],
            capture_output=True)
        dt = time.time() - t0
        with LOCK:
            ST["gpt_ms"].append(int(dt * 1000))
            del ST["gpt_ms"][:-20]
        if r.returncode == 0:
            try:
                return json.loads(r.stdout.decode("utf-8"))
            except Exception as e:
                last = "bad json: %s" % e
        else:
            last = "curl rc=%s %s" % (r.returncode, r.stderr[-160:])
        if k < tries - 1:
            time.sleep(1.0)
    raise RuntimeError(last or "curl failed")


def _json_of(resp):
    txt = resp["choices"][0]["message"]["content"]
    i, j = txt.find("{"), txt.rfind("}")
    if i < 0 or j <= i:
        raise ValueError("no json in reply: %r" % txt[:120])
    return json.loads(txt[i:j + 1])


def sectors(pts, n=12):
    b = [{"n": 0, "min": 9.9} for _ in range(n)]
    for p in pts:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            continue
        x, y = float(p[0]), float(p[1])
        d = math.hypot(x, y)
        if not (SELF_R < d < 30):
            continue
        a = math.atan2(y, x)
        i = int(((a + math.pi / n) % (2 * math.pi)) / (2 * math.pi / n)) % n
        b[i]["n"] += 1
        b[i]["min"] = min(b[i]["min"], d)
    out = []
    for i, v in enumerate(b):
        a = i * 2 * math.pi / n
        if a > math.pi:
            a -= 2 * math.pi
        out.append({"deg": round(math.degrees(a)), "n": v["n"],
                    "clear": round(v["min"], 2)})
    return out


def observe():
    st = dget("/api/state")
    au = dget("/api/auto")
    pose = st.get("pose") or {}
    return {
        "pose": {k: round(pose.get(k, 0), 2) for k in ("x", "y", "yaw")},
        "posture": (st.get("locomotion") or {}).get("posture"),
        "charging": (st.get("bms") or {}).get("charging"),
        "soc": (st.get("bms") or {}).get("soc"),
        "sectors": sectors(st.get("lidar") or []),
        "frontiers": au.get("frontiers") or [],
        "explored_pct": au.get("explored_pct"),
        "cells_visited": au.get("cells_visited"),
        "path_m": au.get("path_m"),
        "block": au.get("block"),
        "hz_l0": au.get("hz_l0"), "hz_l1": au.get("hz_l1"),
        "detections": [
            (d.get("label") or d.get("class") or d.get("name"))
            if isinstance(d, dict) else (d[0] if isinstance(d, (list, tuple)) and d else str(d))
            for d in (st.get("detections") or [])][:8],
    }, au


IMG_BASE = os.environ.get("IMG_URL_BASE", "http://127.0.0.1:8901")
VISION_PERIOD = float(os.environ.get("L2_VISION_PERIOD", "6.0"))
# 相机水平视场角：**没有默认值**。没标定就是 None，绝不拿 90° 去猜角度。
_fov = os.environ.get("CAM_FOV_H", "").strip()
FOV_H_DEG = float(_fov) if _fov else None
BODY_MARGIN = 0.10          # 策略余量，不是物理猜测


def http_get(url, timeout=6):
    """GET 一段 JSON。之前 dog_geom() 调了一个「不存在的 http_get」——
    NameError 被 except 吞掉，dog_geom 永远返回 None，L2 提示词里
    永远写着「机身未标定」（审计#5）。"""
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def dog_geom():
    """机身尺寸一律问狗要：它在线量；没量出来时狗会回退厂家官方尺寸
    （vbot.cn 规格书，见 official_spec.py —— 官方数不是猜测）。
    两者都拿不到才返回 None。"""
    try:
        a = http_get(DOG + "/api/auto", timeout=6)
        g = (a or {}).get("geom") or {}
        eff = g.get("effective") or {}
        if eff.get("half_w") and eff.get("src") in ("measured", "official"):
            return {"half_w": float(eff["half_w"]), "nose": float(eff["nose"]),
                    "corner": float(eff["corner"]), "src": eff["src"]}
        # 兼容旧版 dog_node（stats 里没有 effective）
        if g.get("learned") and g.get("half_w"):
            return {"half_w": float(g["half_w"]), "nose": float(g["nose"]),
                    "corner": float(g["corner"]), "src": "measured"}
    except Exception:
        pass
    return None


VSYS = (
    "你在给一只四足机器狗看路。\n"
    "你要回答的不是「前面有没有点」，而是「哪里有一个它钻得过去的口子」。\n"
    "注意：椅子腿之间的缝、桌子底下的矮缝，看着空但钻不过去——高度不够或宽度不够，"
    "必须判 height_ok=false 或给真实宽度。玻璃门/镜子里的倒影不是通路。\n"
    "只回 JSON，不要别的字：\n"
    '{"openings":[{"u":0.0到1.0的水平位置,"width_m":估计净宽,"height_ok":true/false,'
    '"kind":"door/gap/aisle","why":"一句话"}],'
    '"blocked":true/false,"nearest_m":最近障碍距离,'
    '"glass_or_mirror":true/false,"hand":{"seen":true/false,"u":0.5,"gesture":"伸掌/招手/握拳/无"},'
    '"scene":"一句话"}\n'
    "u=0 是画面最左，u=1 是最右。没有口子就给空数组，不要编。"
)


def _frame(which="left"):
    return urllib.request.urlopen(
        "%s/api/%s.jpg" % (IMG_BASE, which), timeout=12).read()


def look():
    """看一帧，产出「口子」和「手」。这是雷达做不到的两件事：
    语义可通行性（矮缝 vs 门洞）和人机交互手势。"""
    import base64
    imgs = []
    for w in ("left", "right"):
        try:
            imgs.append((w, _frame(w)))
        except Exception:
            pass
    if not imgs:
        raise RuntimeError("相机取帧失败")
    content = [{"type": "text", "text": VSYS}]
    g = dog_geom()
    if g:
        content.append({"type": "text", "text":
                        "%s机身：半宽 %.2fm（全宽 %.2fm），雷达原点到鼻端 %.2fm。"
                        "口子净宽必须明显大于 %.2fm 才钻得过去。"
                        % ("实测" if g.get("src") == "measured" else "官方规格",
                           g["half_w"], 2 * g["half_w"], g["nose"],
                           2 * (g["half_w"] + BODY_MARGIN))})
    else:
        content.append({"type": "text", "text":
                        "机身尺寸尚未标定，不要臆造具体宽度阈值；"
                        "只报你看到的口子相对位置和目测净宽，宁可说不确定。"})
    for w, raw in imgs:
        content.append({"type": "text", "text": "这是%s目：" % w})
        content.append({"type": "image_url", "image_url": {
            "url": "data:image/jpeg;base64," + base64.b64encode(raw).decode()}})
    t0 = time.time()
    resp = chat({"model": LLM_MODEL, "max_tokens": 600,
                 "messages": [{"role": "user", "content": content}]}, timeout=60)
    ms = int((time.time() - t0) * 1000)
    j = _json_of(resp)
    # u → 机体系角度：画面左 = 狗左 = +Y = 正角度。
    # **FOV 没标定就不换算**，宁可不给口子，也不拿猜的视场角编一个方向出来。
    items = []
    j["_fov_known"] = FOV_H_DEG is not None
    for o in (j.get("openings") or []):
        try:
            u = float(o.get("u", 0.5))
            it = {"u": round(u, 3), "width_m": float(o.get("width_m", 0)),
                  "height_ok": bool(o.get("height_ok", True)),
                  "kind": o.get("kind") or "gap", "why": o.get("why", "")}
            if FOV_H_DEG is not None:
                it["ang"] = round(math.radians((0.5 - u) * FOV_H_DEG), 3)
            items.append(it)
        except Exception:
            continue
    j["_items"] = items
    j["_ms"] = ms
    return j


def push_vision(j):
    """把视觉结论落到狗身上：口子登记 + 危险否决。都是带 TTL 的，不会永久锁死。"""
    # 只有「相机视场已标定」且「机身已量出」的口子才送去登记；
    # 缺一样就只有相对位置，没有可信方向，宁可不送。否决(玻璃/近障)不需要方向，照常送。
    items = [it for it in (j.get("_items") or []) if "ang" in it]
    acc = 0
    if items and dog_geom():
        try:
            acc = dpost("/api/auto/passages", {"items": items, "src": "vision"}).get("accepted", 0)
        except Exception as e:
            log("passages push fail", e)
    near = j.get("nearest_m")
    danger = bool(j.get("glass_or_mirror")) or (isinstance(near, (int, float)) and near < 0.35)
    if danger:
        try:
            dpost("/api/auto/veto", {"ttl": VISION_PERIOD + 4.0,
                                     "reason": "玻璃/镜面" if j.get("glass_or_mirror") else "视觉近障 %.2fm" % near,
                                     "info": {"scene": j.get("scene"), "nearest_m": near}})
        except Exception as e:
            log("veto push fail", e)
    elif j.get("blocked") is False:
        try:
            dpost("/api/auto/veto/clear")
        except Exception:
            pass
    return acc


def loop_vision():
    while True:
        time.sleep(VISION_PERIOD)
        if not ST["running"] or ST["no_gpt"]:
            continue
        try:
            j = look()
            acc = push_vision(j)
            with LOCK:
                ST["vision"] = j
                ST["vision_ms"] = j.get("_ms")
                ST["vision_acc"] = acc
                ST["vision_t"] = time.time()
                h = j.get("hand") or {}
                if h.get("seen"):
                    ST["hand"] = {"t": time.time(), "u": h.get("u"),
                                  "gesture": h.get("gesture")}
                    ST["hand_events"] = ST.get("hand_events", [])[-19:] + [ST["hand"]]
                ST["vision_err"] = ""
        except Exception as e:
            with LOCK:
                ST["vision_err"] = "%s: %s" % (type(e).__name__, str(e)[:120])


SYS = (
    "你是机器狗的语义决策层。你只决定「下一步去哪块地方」，"
    "绝不决定速度、绝不决定每一脚——脚下有 20Hz 的反射避障和 5Hz 的探索层在管，"
    "它们会否决任何危险指令。\n"
    "输入给你：狗当前位姿、12 个扇区的点数与净空、已探索比例、"
    "前沿点列表（map 系坐标，前沿=已扫到的空地边缘，往外就是没去过的地方）、看到的物体。\n"
    "规则：\n"
    "1. 默认优先去「没走过的地方」，从 frontiers 里挑一个。\n"
    "2. 用户给了自然语言指令时，以用户意图为准（找门/去窗边/回原点等），"
    "把意图翻译成一个 map 系目标点。\n"
    "3. 目标点必须落在 frontiers 附近或已知的空地上，别凭空造坐标。\n"
    "4. 没有可用前沿且没用户指令时，返回 hold。\n"
    '只输出 JSON：{"why":"一句话理由","x":1.2,"y":-0.8,"hold":false}\n'
    "hold=true 时 x/y 可省略。不要输出别的东西。"
)


def pick_goal(obs, directive):
    """返回 (goal or None, why, src)。GPT 不可用就走启发式，绝不阻塞。"""
    if ST["no_gpt"] or not LLM_KEY:
        return heuristic(obs, directive, "nogpt" if ST["no_gpt"] else "nokey")
    user = {"obs": obs}
    if directive:
        user["user_command"] = directive
    try:
        r = chat({"model": LLM_MODEL,
                  "messages": [{"role": "system", "content": SYS},
                               {"role": "user", "content": json.dumps(user, ensure_ascii=False)}],
                  "max_tokens": 300}, timeout=40)
        d = _json_of(r)
        if d.get("hold"):
            return None, d.get("why", "hold"), "gpt"
        x, y = float(d["x"]), float(d["y"])
        if not (abs(x) < 60 and abs(y) < 60):
            raise ValueError("goal out of range")
        return (x, y), d.get("why", ""), "gpt"
    except Exception as e:
        with LOCK:
            ST["fallbacks"] += 1
            ST["err"] = "GPT %s: %s" % (type(e).__name__, e)
        return heuristic(obs, directive, "fallback")


def heuristic(obs, directive, src):
    """断网兜底：挑离狗最远的前沿（最可能是没去过的方向）。"""
    fr = obs.get("frontiers") or []
    if not fr:
        return None, "没有前沿，保持原地", src
    px, py = obs["pose"]["x"], obs["pose"]["y"]
    best = max(fr, key=lambda f: math.hypot(f[0] - px, f[1] - py))
    return (best[0], best[1]), "断网兜底：去最远前沿 (%.2f,%.2f)" % (best[0], best[1]), src


def loop():
    while True:
        time.sleep(PERIOD)
        if not ST["running"]:
            continue
        try:
            obs, au = observe()
            with LOCK:
                ST["dog"] = obs
                d = ST["directive"]
            goal, why, src = pick_goal(obs, d)
            rec = {"t": round(time.time(), 1), "why": why, "src": src,
                   "goal": [round(goal[0], 2), round(goal[1], 2)] if goal else None,
                   "explored": obs["explored_pct"], "directive": d}
            if goal:
                try:
                    dpost("/api/auto/goal", {"x": goal[0], "y": goal[1], "src": src})
                    rec["sent"] = True
                    with LOCK:
                        ST["goal_sent"] = rec["goal"]
                except Exception as e:
                    rec["sent"] = False
                    rec["err"] = str(e)[:120]
            with LOCK:
                ST["last"] = rec
                ST["decisions"].append(rec)
                del ST["decisions"][:-30]
                ST["ticks"] += 1
                if d and src == "gpt":
                    ST["directive"] = None      # 指令已被消化
            log("pick", src, rec["goal"], why[:60])
        except Exception as e:
            with LOCK:
                ST["err"] = "loop %s: %s" % (type(e).__name__, e)


SAY_SYS = (
    "把用户对机器狗说的一句话，翻译成结构化指令。只输出 JSON。\n"
    '格式：{"kind":"goto|explore|stop|door|hold","text":"复述用户意图","hint":"给决策层的补充说明"}\n'
    "goto=去某个具体地方；explore=去没走过的地方；stop=停下；door=找门；hold=原地待命。\n"
    "不要输出别的东西。"
)


def say(text):
    if ST["no_gpt"] or not LLM_KEY:
        low = text.lower()
        kind = ("stop" if any(k in text for k in ("停", "别动", "stop"))
                else "door" if "门" in text
                else "explore")
        return {"kind": kind, "text": text, "hint": text, "src": "rule"}
    r = chat({"model": LLM_MODEL,
              "messages": [{"role": "system", "content": SAY_SYS},
                           {"role": "user", "content": text}],
              "max_tokens": 200}, timeout=30)
    d = _json_of(r)
    d["src"] = "gpt"
    return d


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _j(self, o, code=200):
        b = json.dumps(o, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.end_headers()

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/api/brain":
            with LOCK:
                o = {k: ST[k] for k in ("running", "no_gpt", "last", "err", "gpt_ms",
                                        "directive", "directive_raw", "ticks",
                                        "fallbacks", "goal_sent")}
                o["decisions"] = ST["decisions"][-12:]
                o["dog"] = ST["dog"]
                o["vision"] = ST.get("vision")
                o["vision_ms"] = ST.get("vision_ms")
                o["vision_acc"] = ST.get("vision_acc")
                o["vision_err"] = ST.get("vision_err", "")
                o["vision_age"] = round(time.time() - ST["vision_t"], 1) if ST.get("vision_t") else None
                o["hand"] = ST.get("hand")
                o["hand_events"] = ST.get("hand_events", [])[-6:]
            try:
                o["auto"] = dget("/api/auto", t=6)
            except Exception as e:
                o["auto"] = {"err": str(e)[:100]}
            return self._j(o)
        return self._j({"err": "not found"}, 404)

    def do_POST(self):
        p = self.path.split("?")[0]
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            body = {}
        if p == "/api/say":
            txt = (body.get("text") or "").strip()
            if not txt:
                return self._j({"ok": False, "err": "empty"}, 400)
            try:
                d = say(txt)
            except Exception as e:
                d = {"kind": "explore", "text": txt, "hint": txt,
                     "src": "fallback", "err": str(e)[:120]}
            with LOCK:
                ST["directive_raw"] = txt
                ST["directive"] = d.get("hint") or txt
            kind = d.get("kind")
            act = None
            try:
                if kind == "stop":
                    dpost("/api/auto/stop")
                    ST["running"] = False
                    act = "stopped"
                else:
                    dpost("/api/auto/start")
                    ST["running"] = True
                    if not ST["started"]:
                        ST["started"] = time.time()
                    act = "started"
            except Exception as e:
                act = "dog err: %s" % str(e)[:100]
            return self._j({"ok": True, "parsed": d, "action": act})
        if p == "/api/look":
            # 按需看一帧（前端「看一眼」按钮 / 验收用）
            try:
                j = look()
                acc = push_vision(j)
                with LOCK:
                    ST["vision"] = j
                    ST["vision_ms"] = j.get("_ms")
                    ST["vision_acc"] = acc
                    ST["vision_t"] = time.time()
                return self._j({"ok": True, "accepted": acc, "vision": j})
            except Exception as e:
                return self._j({"ok": False, "err": "%s: %s" % (type(e).__name__, str(e)[:160])})
        if p == "/api/brain/start":
            try:
                dpost("/api/auto/start")
                ST["running"] = True
                if not ST["started"]:
                    ST["started"] = time.time()
                return self._j({"ok": True})
            except Exception as e:
                return self._j({"ok": False, "err": str(e)[:160]})
        if p == "/api/brain/stop":
            ST["running"] = False
            try:
                dpost("/api/auto/stop")
            except Exception:
                pass
            return self._j({"ok": True})
        if p == "/api/brain/nogpt":
            ST["no_gpt"] = bool(body.get("on"))
            return self._j({"ok": True, "no_gpt": ST["no_gpt"]})
        return self._j({"err": "not found"}, 404)


def main():
    threading.Thread(target=loop, name="l2_loop", daemon=True).start()
    threading.Thread(target=loop_vision, name="l2_vision", daemon=True).start()
    log("L2 语义大脑 http://0.0.0.0:%d/  dog=%s  model=%s  key=%s  period=%.1fs"
        % (PORT, DOG, LLM_MODEL, "有" if LLM_KEY else "无", PERIOD))
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()


if __name__ == "__main__":
    main()