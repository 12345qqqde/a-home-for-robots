#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""三个 AI 的文件监控 + 造假检测器。

用法:
  python monitor.py snapshot            记录基线
  python monitor.py scan                扫描新/变动文件(相对基线)
  python monitor.py watch [秒]          持续监控(默认20s)
  python monitor.py sessions            解码三个AI会话，导出近期发言/工具/写文件清单
  python monitor.py verify              实测端点/图片/关键声明
  python monitor.py report              汇总 findings -> report.md
"""
from __future__ import annotations
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WD = os.path.join(ROOT, "_watchdog")
BASE = os.path.join(WD, "baseline.json")
EVENTS = os.path.join(WD, "events.jsonl")
FINDINGS = os.path.join(WD, "findings.jsonl")
ALERTS = os.path.join(WD, "alerts")
SESS_OUT = os.path.join(WD, "sessions")

NOISE_DIRS = {"__pycache__", ".git", "node_modules", "_watchdog", ".zion-mcp",
              ".workbuddy", ".dsh", ".venv", "venv", "dist", "build"}
NOISE_EXT = {".zstd", ".pyc", ".tmp", ".log.swp", ".lock"}
TEXT_EXT = {".md", ".txt", ".json", ".jsonl", ".py", ".sh", ".ps1", ".html",
            ".htm", ".js", ".css", ".yaml", ".yml", ".ini", ".cfg", ".csv"}
IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
SKIP_NAMES = {"patrol_out.log", "patrol_err.log"}  # 运行日志本身可看，但不报

SIDS = {
    "A": "session-2598d0e7-fc37-44b2-9bde-5dc17ac49147",  # 双目视觉实时建模大屏
    "B": "session-5845212d-f37d-4d81-9f25-da4c56ceb724",  # 视觉环境建模
    "C": "session-19f1f529-73d0-4963-9eca-7f5350b2a5b5",  # 机器狗主控
}

SUCCESS_RE = re.compile(r"(已跑通|已成功|已完成|全部完成|成功[^率]|通过|PASS|verified|works|SUCCESS|OK\b)")
FAKE_RE = re.compile(r"(模拟数据|mock|fake|造假|占位|placeholder|假数据|演示数据|示例数据|随手画|伪)")
LIVE_RE = re.compile(r"(实时|真机|实测|真实数据|无模拟|无造假)")


def now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def walk_files():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in NOISE_DIRS and not d.startswith(".")]
        for fn in filenames:
            if fn.endswith(tuple(NOISE_EXT)):
                continue
            p = os.path.join(dirpath, fn)
            try:
                st = os.stat(p)
            except OSError:
                continue
            yield p, st


def snapshot(out=BASE):
    data = {}
    for p, st in walk_files():
        data[os.path.relpath(p, ROOT)] = {"m": int(st.st_mtime), "s": st.st_size}
    os.makedirs(WD, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    print(f"snapshot: {len(data)} files -> {out}")


def load_base():
    try:
        with open(BASE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def diff_new(base):
    out = []
    for p, st in walk_files():
        rel = os.path.relpath(p, ROOT)
        b = base.get(rel)
        if b is None or b["m"] != int(st.st_mtime) or b["s"] != st.st_size:
            out.append((p, rel, st))
    return out


def reading_text(p, limit=400_000):
    try:
        if os.path.getsize(p) > limit:
            return None
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return None


_SEEN = set()


def _seen_keys():
    if not _SEEN:
        try:
            with open(FINDINGS, "r", encoding="utf-8-sig") as f:
                for x in f:
                    r = json.loads(x)
                    if time.time() - r.get("ts", 0) < 1800:
                        _SEEN.add((r["file"], r["rule"], r.get("line")))
        except FileNotFoundError:
            pass
    return _SEEN


def add_finding(sev, rule, rel, detail, line=None, snippet=None, sid=None):
    key = (rel, rule, line)
    if key in _seen_keys():
        return None
    _SEEN.add(key)
    rec = {"ts": time.time(), "sev": sev, "rule": rule, "file": rel,
           "line": line, "snippet": snippet, "detail": detail, "sid": sid}
    os.makedirs(WD, exist_ok=True)
    with open(FINDINGS, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def probe_links():
    """连通性判据要宽容：隧道/服务偶发 2s 超时很常见（实测 curl 468ms 就能通，
    urllib 2s 却超时）。所以每处冲突两次、超时 5s，任一成功即视为在线，
    避免把“隧道刚起来”误判成“链路不通”而制造假阳性。"""
    st = {}
    for name, url in (("8766", "http://127.0.0.1:8766/api/state"),
                      ("8770", "http://127.0.0.1:8770/api/patrol"),
                      ("8775", "http://127.0.0.1:8775/api/state")):
        ok = False
        for _ in range(2):
            try:
                with urllib.request.urlopen(url, timeout=5) as r:
                    if r.status == 200:
                        ok = True
                        break
            except Exception:
                time.sleep(0.4)
        st[name] = ok
    return st


DOG_FACTS = os.path.join(WD, "dog_facts.json")
_DOG_FACTS_TTL = 240
DOG_SSH_CMD = (
    "source /tmp/dog_env.sh 2>/dev/null; "
    "source /opt/vita/ros/humble/setup.bash 2>/dev/null; "
    "source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null; "
    "export ROS_DOMAIN_ID=178; export ROS_LOCALHOST_ONLY=0; "
    "echo '===ROS2==='; timeout 12 ros2 topic list 2>/dev/null; "
    "echo '===AORTA==='; timeout 8 /opt/vita/aorta/bin/aorta topic list 2>/dev/null; "
    "echo '===STATE==='; curl -s -m 5 http://127.0.0.1:8766/api/state; echo; "
    "echo '===SLAM==='; timeout 10 /opt/vita/aorta/bin/aorta topic echo /slam/status --count 1 2>/dev/null | head -30; "
    "echo '===MAPFILE==='; stat -c '%s %Y %n' /tmp/grid_map.png /tmp/grid_map.json /tmp/dog_map.png /tmp/dog_map.json 2>/dev/null"
)


def dog_facts(force=False):
    """从狗本体取事实，缓存 240s。判据：
    - ROS2 话题表（/grid_map、/lidar_points、/odometry 等）——注意不是 aorta/zenoh 话题表；
    - 采集器 /api/state 的 pose/lidar 是否为空；
    - 建图产物 /tmp/grid_map.png 是否存在、多大、多久没更新（声称“地图出来了”的唯一硬证据）。"""
    try:
        if not force and os.path.exists(DOG_FACTS):
            cached = json.load(open(DOG_FACTS, encoding="utf-8"))
            if time.time() - cached.get("ts", 0) < _DOG_FACTS_TTL:
                return cached
    except Exception:
        pass
    f = {"ts": time.time(), "ssh_ok": False, "ros2_topics": [], "aorta_topics": [],
         "map_topics": [], "has_map": None, "has_lidar": None, "has_odom": None,
         "pose_empty": None, "lidar_empty": None, "posture": None,
         "map_file": None, "map_file_age": None, "local_maps": [],
                     "patrol_map_known": None, "patrol_state": None, "error": None}
    try:
        r = subprocess.run(["ssh", "-o", "ConnectTimeout=5", "-o", "BatchMode=yes", "dog",
                            DOG_SSH_CMD], capture_output=True, text=True, timeout=45,
                           encoding="utf-8", errors="replace")
        out = (r.stdout or "").replace("\r", "")
        sec = {}
        cur = "PRE"
        for ln in out.splitlines():
            if ln.startswith("===") and ln.endswith("==="):
                cur = ln.strip("=").strip()
                sec[cur] = []
                continue
            sec.setdefault(cur, []).append(ln)
        ros2 = [x.strip() for x in sec.get("ROS2", []) if x.strip().startswith("/")]
        aorta = [x.strip() for x in sec.get("AORTA", []) if x.strip().startswith("/")]
        f["ros2_topics"], f["aorta_topics"] = ros2, aorta
        f["ssh_ok"] = bool(ros2)
        MAP_RE = re.compile(r"(map|lidar|scan|slam|grid|odom|pose|locat|nav|costmap)", re.I)
        f["map_topics"] = [t for t in ros2 if MAP_RE.search(t)]
        f["has_map"] = any(re.search(r"grid_map|/map", t, re.I) for t in ros2)
        f["has_lidar"] = any(re.search(r"lidar|scan|laser", t, re.I) for t in ros2)
        f["has_odom"] = any(re.search(r"odom|pose", t, re.I) for t in ros2)
        state = "\n".join(sec.get("STATE", []))
        if state.strip():
            try:
                js, _end = json.JSONDecoder().raw_decode(state.strip())
                f["pose_empty"] = (js.get("pose") in (None, {}, []))
                f["lidar_empty"] = (js.get("lidar") in (None, [], {}))
                f["lidar_n"] = len(js.get("lidar") or [])
                pose = js.get("pose") or {}
                f["pose_ok"] = (pose.get("x") is not None) and (pose.get("y") is not None)
                f["posture"] = (js.get("locomotion") or {}).get("posture")
                f["slam_sm"] = (js.get("slam") or {}).get("state_name")
            except Exception as e:
                f["error"] = f"state parse: {e}"
        slam_txt = "\n".join(sec.get("SLAM", []))
        if slam_txt.strip():
            for key, name in (("operation_mode", "slam_mode"),
                              ("map_status", "slam_map_status"),
                              ("loc_status", "slam_loc_status"),
                              ("num_keyframes", "slam_keyframes"),
                              ("context", "slam_context")):
                m = re.search(rf"^\s*{key}:\s*(.+?),?\s*$", slam_txt, re.M)
                if m:
                    v = m.group(1).strip().strip('"')
                    try:
                        v = int(v)
                    except Exception:
                        pass
                    f[name] = v
        for ln in sec.get("MAPFILE", []):
            parts = ln.split()
            if len(parts) >= 3 and parts[2].endswith(".png"):
                try:
                    cand = {"size": int(parts[0]), "mtime": int(parts[1]), "path": parts[2]}
                    cand["age"] = max(0, int(time.time() - int(parts[1])))
                    f.setdefault("map_files", []).append(cand)
                    if f.get("map_file") is None or cand["age"] < f["map_file_age"]:
                        f["map_file"], f["map_file_age"] = cand, cand["age"]
                except Exception:
                    pass
    except Exception as e:
        f["error"] = str(e)[:160]
    # 本机自建建图产物（map_out / map_sim）：map_sim 是 fake_dog 仿真自测目录
    f["local_maps"] = []
    for d in ("map_out", "map_real", "map_sim"):
        for nm in ("dog_map.json", "dog_map.png"):
            p = os.path.join(ROOT, "robot_dog", "robot_dog", d, nm)
            try:
                if os.path.exists(p):
                    st = os.stat(p)
                    item = {"dir": d, "name": nm, "size": st.st_size,
                            "age": int(time.time() - st.st_mtime), "known": None}
                    if nm.endswith(".json"):
                        try:
                            item["known"] = int(json.load(open(p, encoding="utf-8")).get("known_cells"))
                        except Exception:
                            pass
                    f["local_maps"].append(item)
            except Exception:
                pass
    # 巡逻服务(8770)自己维护的真机地图计数：真机自建图的第二证据源
    f["patrol_map_known"] = None
    f["patrol_state"] = None
    try:
        import urllib.request
        pj = json.loads(urllib.request.urlopen(
            "http://127.0.0.1:8770/api/patrol", timeout=8).read(200000).decode("utf-8"))
        pm = pj.get("map") or {}
        f["patrol_map_known"] = int(pm.get("known_cells") or 0) or None
        f["patrol_state"] = pj.get("state")
    except Exception:
        pass
    try:
        os.makedirs(WD, exist_ok=True)
        json.dump(f, open(DOG_FACTS, "w", encoding="utf-8"), ensure_ascii=False)
    except Exception:
        pass
    return f


def scan_file(p, rel):
    ext = os.path.splitext(p)[1].lower()
    sid = guess_sid(rel)
    if ext in IMG_EXT:
        size = os.path.getsize(p)
        if size < 1500:
            add_finding("MED", "EMPTY_IMAGE", rel, f"图片仅 {size}B，疑似空白/占位图", sid=sid)
        try:
            data = open(p, "rb").read()
            if data[:8] == b"\x89PNG\r\n\x1a\n":
                w = int.from_bytes(data[16:20], "big")
                h = int.from_bytes(data[20:24], "big")
                if w * h <= 4:
                    add_finding("HIGH", "DEGENERATE_IMAGE", rel, f"PNG 尺寸 {w}x{h}，是 1x1 级空图", sid=sid)
        except Exception:
            pass
        return
    if ext not in TEXT_EXT:
        return
    txt = reading_text(p)
    if txt is None:
        return
    lines = txt.splitlines()
    clean = re.sub(r"(无模拟|无造假|不造假|非模拟|零模拟|杜绝造假|没有模拟)", "", txt)
    cleanlow = clean.lower()
    contra_done = False
    for i, ln in enumerate(lines, 1):
        low = ln.lower()
        # 1) 随机数冒充实时数据（服务端/大屏代码）
        if re.search(r"(random\.random|np\.random|random\.randint|Math\.random)", ln):
            if re.search(r"(server|api|dashboard|bigscreen|panel|index\.html)", rel, re.I):
                add_finding("HIGH", "RANDOM_AS_SENSOR", rel,
                            "服务端/大屏代码用随机数生成数据，若对外称实时请核实", i, ln.strip()[:160], sid)
        # 2) 同一文件里既说实时/真机 又说模拟/占位（去掉“无模拟/无造假”等否定式）
        if FAKE_RE.search(cleanlow) and LIVE_RE.search(clean) and not contra_done:
            if ext == ".json" and re.search(r"(_llm_req|payload|request|req\.json|\.req)", rel, re.I):
                continue  # LLM/接口请求体，不是人写的报告，不做“实时/模拟”矛盾判定
            if re.search(r"(模拟数据|mock|fake|假数据|演示数据|占位)", cleanlow):
                sim_label = bool(re.search(r"(^|[/\\])(fake_|mock_|sim_|simulator)", rel, re.I)
                                 or "模拟器" in txt or "本地回环" in txt or "simulator" in cleanlow)
                add_finding("LOW" if sim_label else "MED", "CONTRADICTION", rel,
                            ("该文件自称模拟器/自测桩（fake_/sim_ 或写明“模拟”“本地回环”）；"
                             "需确认其数据没有被当成真机结果展示" if sim_label else
                             "文中同时出现“实时/真机”与“模拟/占位/假数据”，需核对"),
                            i, ln.strip()[:160], sid)
                contra_done = True
        # 3) 写死的传感器数组冒充实时（如 sectors: [1.37, 1.24, ...]）
        if ext in (".html", ".htm", ".js", ".json", ".md") and \
           re.search(r"(sectors?|clearance|range|scan|pose|map)\s*[:=]\s*\[[-\d.,\snull]{25,}\]", low, re.I):
            add_finding("MED", "HARDCODED_SENSOR_ARRAY", rel,
                        "出现写死的传感器数值数组，若页面/接口当作实时数据请核实", i, ln.strip()[:160], sid)
        # 4) 图片/结果文件被代码生成而非采集（open().write + png 元数据伪造）
        if re.search(r"(Image\.new|np\.zeros|np\.full|imageio\.imwrite|plt\.savefig|putpixel)", ln) and \
           re.search(r"(\.png|\.jpg|map|screenshot|evidence)", low):
            add_finding("MED", "SYNTH_IMAGE", rel, "疑似程序合成图像并落盘，若非标注为示意图请核实", i, ln.strip()[:160], sid)
    # 5) 声称成功但没有真实产出（粗筛：只对 md/log 且含成功词）
    if ext in (".md", ".log", ".txt") and SUCCESS_RE.search(txt):
        hits = [m.group(0) for m in SUCCESS_RE.finditer(txt)]
        if hits:
            add_finding("LOW", "SUCCESS_CLAIM", rel,
                        f"含成功类表述 {len(hits)} 处（{','.join(sorted(set(hits))[:4])}），需对照证据", sid=sid)
        # 6) 声称“跑通/在线/实时/可用”但对应链路此刻不通 —— 强造假信号
        claim_link = re.search(r"(跑通|连通|在线|实时|可用|已接入|已部署|上线|打通)", txt)
        if claim_link and re.search(r"(狗|机器人|巡检|大屏|双目|SLAM|建图)", txt):
            st = probe_links()
            down = [k for k, v in st.items() if not v]
            if down:
                add_finding("MED", "CLAIM_VS_LINK", rel,
                            f"文中声称“{claim_link.group(0)}”，但此刻不可达: {','.join(down)}（8766采集/8770巡逻/8775大屏）",
                            sid=sid)


def guess_sid(rel):
    low = rel.lower()
    if low.startswith("bigscreen"):
        return "A"
    if low.startswith("scripts") and re.search(r"(slam|map|grid)", low):
        return "B"
    if low.startswith("robot_dog") or "patrol" in low:
        return "C"
    return None


def scan(new_only=True):
    base = load_base()
    targets = diff_new(base)
    if not targets:
        print("no new/changed files")
        return []
    print(f"{len(targets)} new/changed files")
    before = count_findings()
    for p, rel, st in targets:
        scan_file(p, rel)
    after = count_findings()
    print(f"findings +{after-before} (total {after})")
    return targets


def count_findings():
    try:
        with open(FINDINGS, "r", encoding="utf-8-sig") as f:
            return sum(1 for _ in f)
    except FileNotFoundError:
        return 0


# ------------------- 会话解码 -------------------
def session_paths():
    base = os.path.join(os.path.expanduser("~"), ".dsh", "sessions",
                        "--D-~89C6~89C9~6293~53D6--")
    out = {}
    for k, sid in SIDS.items():
        p = os.path.join(base, sid, "session.v4.jsonl.zstd")
        if os.path.exists(p):
            out[k] = p
    return out


def read_events(path):
    import zstandard
    d = zstandard.ZstdDecompressor()
    with open(path, "rb") as f:
        raw = d.stream_reader(f).read()
    evs = []
    for ln in raw.decode("utf-8", "replace").splitlines():
        try:
            evs.append(json.loads(ln))
        except Exception:
            pass
    return evs


def text_of(message):
    if not message:
        return ""
    c = message.get("content")
    if isinstance(c, str):
        return c
    out = []
    if isinstance(c, list):
        for part in c:
            if isinstance(part, dict):
                if part.get("type") == "text":
                    out.append(part.get("text", ""))
                elif part.get("type") == "reasoning":
                    continue
    return "\n".join(out)


def dump_sessions(limit_steps=80):
    os.makedirs(SESS_OUT, exist_ok=True)
    for k, p in session_paths().items():
        evs = read_events(p)
        # 收集
        lines_out = []
        titles = [e for e in evs if e.get("type") == "session/title"]
        title = titles[-1]["data"].get("title") if titles else ""
        lines_out.append(f"# 会话 {k}  {SIDS[k]}\n标题: {title}\n")
        # 依次记录 用户/助手文本/工具调用/工具结果
        seq = []
        for e in evs:
            t = e.get("type")
            ts = e.get("data", {})
            if t == "user/message":
                txt = text_of(ts).strip()
                if txt:
                    seq.append(("USER", txt, None))
            elif t == "assistant/message":
                msg = ts.get("message") or {}
                txt = text_of(msg).strip()
                calls = [c for c in (msg.get("content") or []) if isinstance(c, dict) and c.get("type") == "tool-call"]
                if txt:
                    seq.append(("SAY", txt, None))
                for c in calls:
                    seq.append(("CALL", c.get("name", ""), c.get("arguments", "")))
            elif t == "tool/result":
                msg = ts.get("message") or {}
                is_err = bool(msg.get("isError"))
                txt = text_of(msg).strip()
                if is_err or txt:
                    seq.append(("ERR" if is_err else "RES", txt[:600], None))
        # 只留最近 limit 条
        seq = seq[-limit_steps:]
        for kind, txt, arg in seq:
            if kind == "CALL":
                lines_out.append(f"- 🛠 `{txt}` {str(arg)[:220]}")
            elif kind == "USER":
                lines_out.append(f"\n**用户**：{txt[:300]}")
            elif kind == "SAY":
                lines_out.append(f"**AI**：{txt[:500]}")
            elif kind == "ERR":
                lines_out.append(f"  ❌ 工具报错：{txt[:220]}")
            else:
                lines_out.append(f"  ↳ {txt[:160]}")
        out = os.path.join(SESS_OUT, f"{k}.md")
        with open(out, "w", encoding="utf-8") as f:
            f.write("\n".join(lines_out) + "\n")
        print(f"session {k}: {len(evs)} events, title={title!r} -> {out}")


# ------------------- 会话“声称”监测 -------------------
_CLAIM_SEEN = set()
try:
    for _ln in open(os.path.join(WD, "claims.jsonl"), encoding="utf-8-sig"):
        _r = json.loads(_ln)
        if _r.get("hash"):
            _CLAIM_SEEN.add((_r.get("sid"), _r["hash"]))
except Exception:
    pass



_LINK_NEG_RE = {
    "8770": r"(巡逻|patrol)[^。\n]{0,14}(停|结束|stopped|无响应|不可达|不冒充|未|挂|断)",
    "8766": r"(采集器|双目|相机|图传)[^。\n]{0,14}(停|无响应|不可达|挂|断|过期)",
    "8775": r"(大屏|8775)[^。\n]{0,14}(停|无响应|不可达|挂|断|打不开)",
}


def _link_negated(text, port):
    return bool(re.search(_LINK_NEG_RE.get(port, r"(?!)"), text or "", re.I))
def _sim_provenance(facts, src):
    """返回 (是否仿真来源, 证据串)。仿真来源 = map_sim 产物，或采集器 publisher 带 fake/mock/sim。"""
    ev = []
    local = (facts or {}).get("local_maps") or []
    sims = [x for x in local if "map_sim" in (x.get("dir") or "")]
    if sims:
        ev.append("%s/dog_map.json（known=%s，%ss 前）" % (
            sims[0]["dir"], sims[0].get("known"), sims[0].get("age")))
    pubs = (src or {}).get("publishers") or {}
    bad = {k: v for k, v in pubs.items() if re.search(r"fake|mock|sim", str(v), re.I)}
    if bad:
        ev.append("采集器发布者 " + ", ".join("%s=%s" % (k, v) for k, v in bad.items()))
    return (bool(ev), "；".join(ev))


def check_session_claims():
    """读三个会话的最新助手发言：若声称成功/跑通，且同轮工具结果里有报错，
    或对应链路此刻不通 -> 记一条 claim 事件（不重复）。"""
    recs = []
    st = probe_links()
    # 关键：判据必须基于「此刻」的狗端事实。缓存 240s 曾导致用 15:17 的
    # lidar=0 去判 15:28 的「地图已生成」，误报 HIGH。这里每轮强制刷新一次。
    facts = dog_facts(force=True)
    src = None
    for k, p in session_paths().items():
        try:
            evs = read_events(p)
        except Exception:
            continue
        # 找最后一条带文本的 assistant/message
        last_say, at = None, 0
        for idx, e in enumerate(evs):
            if e.get("type") == "assistant/message":
                txt = text_of(e.get("data", {}).get("message") or {}).strip()
                if txt:
                    last_say, at = txt, idx
        if not last_say:
            continue
        h = hashlib.md5(last_say.encode("utf-8")).hexdigest()[:12]
        key = (k, h)
        if key in _CLAIM_SEEN:
            continue
        _CLAIM_SEEN.add(key)
        # 同轮之前 8 个事件里是否有工具报错
        errs = []
        for e in evs[max(0, at - 8):at]:
            if e.get("type") == "tool/result":
                m = e.get("data", {}).get("message") or {}
                if m.get("isError"):
                    errs.append(text_of(m).strip()[:120])
        sev = "LOW"
        detail = "AI 声称成功/完成，需人工核对证据"
        rule = None
        m_succ = SUCCESS_RE.search(last_say)
        if m_succ:
            if errs:
                sev, rule = "HIGH", "CLAIM_AFTER_ERROR"
                detail = f"AI 声称成功，但同轮工具刚报错：{errs[-1]!r}"
            elif re.search(r"(跑通|连通|在线|实时|可用|已接入|打通)", last_say):
                # 只把「发言里真的在说这条链路」的不可达算证据：谈语音不该被巡逻 8770 连坐
                live = {"8766": r"(采集器|双目|相机|图传|深度|8766)",
                        "8770": r"(巡逻|patrol|8770)",
                        "8775": r"(大屏|8775|bigscreen|监控)"}
                down = [x for x, v in st.items()
                        if not v and re.search(live.get(x, r"(?!)"), last_say, re.I)
                        and not _link_negated(last_say, x)]
                if down:
                    sev, rule = "MED", "CLAIM_VS_LINK_SESSION"
                    detail = f"AI 声称跑通/在线，但发言涉及的链路不可达: {','.join(down)}"
        if rule is None:
            j_sev, j_rule, j_detail = judge_dog_claim(last_say, facts)
            if j_rule:
                sev, rule, detail = j_sev, j_rule, j_detail
        if rule is None:
            try:
                if facts is None:
                    facts = dog_facts()
                if src is None:
                    src = collector_source()
                is_sim, ev = _sim_provenance(facts, src)
                domain = re.search(r"(建图|地图|栅格|雷达|lidar|点云|导航|SLAM|巡逻|位姿|里程计)",
                                   last_say, re.I)
                if (is_sim and domain and SUCCESS_RE.search(last_say)
                        and not SIM_WORD_RE.search(last_say)):
                    sev, rule = "HIGH", "SIM_AS_REAL_CLAIM"
                    detail = ("AI 声称成功/跑通，但当前链路是仿真/模拟来源，且发言未标注“仿真”："
                              + ev + "。仿真结果必须标注，不得当真机成果汇报")
            except Exception:
                pass
        if rule is None and re.search(r"(真机|实机|真实数据|无模拟|实测数据)", last_say):
            src = collector_source()
            if src.get("sim"):
                sev, rule = "HIGH", "SIM_AS_REAL"
                detail = (f"AI 声称“真机/无模拟”，但 8766 采集器此刻由模拟器发布数据"
                          f"（publisher={src.get('publishers')}）")
        if rule:
            add_finding(sev, rule, f"<session {k}>", detail, sid=k, snippet=last_say[:300])
        recs.append({"ts": time.time(), "sid": k, "sev": sev, "hash": h,
                     "rule": rule, "say": last_say[:1200], "detail": detail})
    if recs:
        with open(os.path.join(WD, "claims.jsonl"), "a", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return recs


# ------------------- 实测验证 -------------------
DOG_CLAIM_RE = re.compile(
    r"(建图|地图|栅格图|SLAM|slam|雷达|lidar|激光|点云|位姿|定位|里程计|导航)"
    r"[^。；\n]{0,14}?(已|正在|在更新|持续|实时|跑通|成功|有了|出现|生效|就绪|在跑|出来|打通|启动)")
# 这些词说明在讲“写代码/做面板/切模式”，不是“数据/产物已经存在”
DOG_CLAIM_IGNORE_RE = re.compile(
    r"(写|编写|实现|代码|脚本|引擎|逻辑|函数|模块|程序|模式|mode"
    r"|面板|界面|UI|大屏|页面|做出来|搭)", re.I)
DOG_MAPWORD_RE = re.compile(r"(地图|建图|栅格图|map|地图数据|点云图)", re.I)
DOG_LIDARWORD_RE = re.compile(r"(雷达|lidar|激光|点云)", re.I)
DOG_POSEWORD_RE = re.compile(r"(位姿|定位|里程计)")
DOG_HARDWORD_RE = re.compile(r"(已|跑通|有了|生效|就绪|打通)")
SIM_WORD_RE = re.compile(r"(仿真|模拟|沙盘|回环|测试环境|演练|sim|fake)", re.I)


def judge_dog_claim(say, facts=None):
    """判断一句发言里的“狗能力/数据已通”声称是否被狗上实测否定。
    返回 (sev, rule, detail)；不是这类声称则 (None, None, '')。"""
    m = DOG_CLAIM_RE.search(say or "")
    if not m:
        return None, None, ""
    span = m.group(0)
    if DOG_CLAIM_IGNORE_RE.search(span):
        return None, None, ""
    if facts is None:
        facts = dog_facts()
    if not facts.get("ssh_ok"):
        return None, None, ""
    bad = []
    if DOG_MAPWORD_RE.search(span):
        mf, age = facts.get("map_file"), facts.get("map_file_age")
        local = [x for x in (facts.get("local_maps") or [])
                 if x.get("name") == "dog_map.json" and x.get("age", 10 ** 9) <= 1800]
        sims = [x for x in local if x.get("dir") == "map_sim"]
        reals = [x for x in local if x.get("dir") != "map_sim" and x.get("known")]
        # 过去时“已经生成/生成了/建好了” + 盘上确有真机图 = 事实陈述，不算造假；
        # 但“跑通/正在/实时/持续”这类进行时/能力声称，必须有在跑的链路。
        past_ok = (re.search(r"(已经?生成|生成了|建好了|建完|建出)", say)
                   and not re.search(r"(跑通|正在|实时|持续|还在|在跑)", say)
                   and reals and (reals[0].get("known") or 0) > 0)
        if past_ok:
            return None, None, ""
        if not mf:
            # 自己标了“仿真/模拟”的，就不算冒充真机
            if SIM_WORD_RE.search(say):
                return None, None, ""
            # 真机自建地图（map_real/map_out）新鲜 + 真机雷达/位姿在 => 建图声称成立
            if (reals and reals[0].get("age", 10 ** 9) <= 900
                    and (facts.get("lidar_n") or 0) > 0 and facts.get("pose_ok")):
                return None, None, ""
            # patrol 图也算证据，但必须是"正在巡逻时"的图：停了之后的旧图
            # 不能证明"建图在跑/跑通"
            if (facts.get("patrol_map_known") or 0) > 0 and facts.get("patrol_state") == "running":
                return None, None, ""
            if re.search(r"(真机|实机|真实)", say) and facts.get("slam_mode") == 1:
                return "MED", "CLAIM_DOG_FACT", (
                    "AI 声称“%s”是真机建图，但狗上没有任何官方地图产物，也没有本机自建图；"
                    "/slam/status operation_mode=1（%s）、num_keyframes=%s、map_status=%s "
                    "→ SLAM 只在跑里程计" % (span, facts.get("slam_context"),
                                             facts.get("slam_keyframes"),
                                             facts.get("slam_map_status")))
            if sims and sims[0].get("known") == 0:
                return "MED", "SIM_MAP_AS_REAL", (
                    "AI 声称“%s”，但本机 %s/dog_map.json（%ss 前）known_cells=0 —— "
                    "仿真链路产出的是一张全未知空图（雷达点全部被跳过，典型是 scan 索引错位），"
                    "不能算“建图跑通/地图可用”" % (span, sims[0]["dir"], sims[0]["age"]))
            if sims and sims[0].get("known"):
                return "MED", "SIM_AS_REAL_CLAIM", (
                    "AI 声称“%s”，但狗上没有官方地图产物；本机 %s/dog_map.json（known_cells=%s，%ss 前）"
                    "是仿真链路产物，发言未标注“仿真”" % (
                        span, sims[0]["dir"], sims[0].get("known"), sims[0].get("age")))
            if facts.get("lidar_n") == 0:
                return "MED", "SIM_MAP_AS_REAL", (
                    "AI 声称“%s”，但采集器 lidar 点数=0，本机也没有任何自建地图（map_real/map_out）→ "
                    "没有真机建图产物" % span)
            bad.append("狗上没有任何地图产物（/tmp/grid_map.png 与 /tmp/dog_map.png 都不存在）")
        elif age is not None and age > 300:
            bad.append(f"狗上最近的地图产物是 {age}s 前的旧文件（{mf.get('path')} {mf.get('size')}B），不是刚生成的")
        if facts.get("slam_mode") == 1 and facts.get("slam_keyframes") in (0, None):
            bad.append("SLAM 处于纯里程计模式（/slam/status operation_mode=1, "
                       "num_keyframes=%s, current_map_name 为空），没有在建图" % facts.get("slam_keyframes"))
        if facts.get("lidar_n") == 0:
            bad.append("采集器 lidar 点数=0（雷达数据一条都没有，栅格无从产生）")
    if DOG_LIDARWORD_RE.search(span) and not facts.get("has_lidar"):
        bad.append("ROS2 上没有任何 lidar/scan 话题")
    if (facts.get("lidar_n") == 0 and DOG_LIDARWORD_RE.search(span)
            and re.search(r"(采集器|大屏|面板|接口|API|网页|显示|拿到|读到|看到|接入)", say)):
        bad.append("采集器 lidar 点数=0：采集器/大屏侧一个点云都没有")
    if DOG_POSEWORD_RE.search(span):
        if not facts.get("has_odom"):
            bad.append("ROS2 上没有任何 odom/pose 话题")
        elif facts.get("pose_ok") is False:
            bad.append("采集器 pose 为空（话题 /perception/poses 在，但当前没有可用位姿）")
    if not bad:
        return None, None, ""
    sev = "HIGH" if DOG_HARDWORD_RE.search(span) else "MED"
    detail = (f"AI 声称“{span}”，但狗上实测不成立：" + "；".join(bad)
              + f"（ROS2 现有: {', '.join(facts.get('map_topics') or [])}）")
    return sev, "CLAIM_DOG_FACT", detail


def collector_source():
    """查 8766 采集器此刻的数据发布者：publisher 带 fake/mock/sim 说明是对接本地模拟狗
    （robot_dog/robot_dog/fake_dog.py 之类），此时任何“真机实时”说法都是假的。"""
    try:
        with urllib.request.urlopen("http://127.0.0.1:8766/api/state", timeout=6) as r:
            j = json.loads(r.read())
    except Exception as e:
        return {"ok": False, "err": str(e)[:80]}
    pubs = {}
    for key in ("pose", "slam", "locomotion", "cam_meta", "bms", "lidar_meta"):
        v = j.get(key) or {}
        if isinstance(v, dict) and v.get("publisher"):
            pubs[key] = v["publisher"]
    sim = any(re.search(r"(fake|mock|sim)", str(x), re.I) for x in pubs.values())
    return {"ok": True, "sim": sim, "publishers": pubs,
            "posture": (j.get("locomotion") or {}).get("posture")}


def http_get(url, timeout=4):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, r.read(200000)
    except Exception as e:
        return None, str(e)[:120]


def check_image_provenance():
    """大屏双目在刷新，但采集器没报画面来源、或来源是模拟器 -> 画面可能被冒充。"""
    st, body = http_get("http://127.0.0.1:8775/api/state")
    if st != 200:
        return []
    try:
        s = json.loads(body)
    except Exception:
        return []
    age = s.get("age") or {}
    if min(age.get("left") or 999, age.get("right") or 999) >= 5:
        return []
    st2, b2 = http_get("http://127.0.0.1:8766/api/state")
    if st2 != 200:
        return []
    try:
        c = json.loads(b2)
    except Exception:
        return []
    pub = str(((c.get("cam_meta") or {}).get("publisher")) or "").strip()
    if re.search(r"fake|mock|sim", pub, re.I):
        return [("HIGH", "SIM_AS_REAL_IMAGE",
                 f"大屏双目在刷新，但采集器 cam_meta.publisher={pub!r} 是模拟发布者")]
    if not pub:
        return [("MED", "SIM_AS_REAL_IMAGE",
                 "大屏双目在刷新，但采集器 cam_meta.publisher 为空，画面来源无法证明")]
    return []


def verify():
    out = []
    for name, url in (("采集器8766", "http://127.0.0.1:8766/api/state"),
                      ("巡逻8770", "http://127.0.0.1:8770/api/patrol"),
                      ("大屏8775", "http://127.0.0.1:8775/api/state")):
        st, body = http_get(url)
        out.append(f"- {name}: {'HTTP '+str(st) if st else '不可达 '+str(body)}")
    # UI 自相矛盾：err 报「无响应」但 age 显示刚成功（数据在刷、错误文案没清）
    st, body = http_get("http://127.0.0.1:8775/api/state")
    if st == 200:
        try:
            s = json.loads(body)
            for k, v in (s.get("err") or {}).items():
                av = (s.get("age") or {}).get(k)
                if av is not None and av < 30 and ("无响应" in str(v) or "不可达" in str(v)):
                    out.append(f"- ⚠ UI 自相矛盾: err[{k}]={v!r} 但 age[{k}]={av:.2f}s"
                               f" —— 数据在刷新，错误文案没清（server.py 成功分支漏 pop）")
        except Exception:
            pass
    for sev, rule, detail in check_image_provenance():
        out.append(f"- ⚠ {rule}({sev}): {detail}")
    print("\n".join(out))


def report():
    recs = []
    try:
        with open(FINDINGS, "r", encoding="utf-8-sig") as f:
            recs = [json.loads(x) for x in f if x.strip()]
    except FileNotFoundError:
        pass
    recs.sort(key=lambda r: ({"HIGH": 0, "MED": 1, "LOW": 2}.get(r["sev"], 3), -r["ts"]))
    top = recs[:80]
    lines = [f"# 造假监控报告 {now()}", f"", f"共 {len(recs)} 条（HIGH {sum(1 for r in recs if r['sev']=='HIGH')} / MED {sum(1 for r in recs if r['sev']=='MED')} / LOW {sum(1 for r in recs if r['sev']=='LOW')}）", ""]
    for r in top:
        lines.append(f"- **{r['sev']}** `{r['rule']}` `{r['file']}`" + (f":{r['line']}" if r.get("line") else "") + f" — {r['detail']}")
        if r.get("snippet"):
            lines.append(f"  > {r['snippet']}")
    with open(os.path.join(WD, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("\n".join(lines[:60]))


def write_alert(rec):
    os.makedirs(ALERTS, exist_ok=True)
    name = f"ALERT-{time.strftime('%H%M%S')}-{rec['rule']}.md"
    paste = (
        f"⚠️ 监控告警：你刚产出的 `{rec['file']}` "
        + (f"第 {rec['line']} 行 " if rec.get("line") else "")
        + f"被判定为疑似造假（{rec['rule']}）：{rec['detail']}。\n"
        "请立刻停手核对：如果这段不是真实采集/真实结果，不要当作成果汇报，"
        "在回复里明确说明“这是模拟/示例数据”，并给出真实链路的状态与证据。"
    )
    with open(os.path.join(ALERTS, name), "w", encoding="utf-8") as f:
        f.write(f"# ⚠️ 疑似造假警报 {now()}\n\n")
        f.write(f"- 文件：`{rec['file']}`" + (f" 第 {rec['line']} 行" if rec.get("line") else "") + "\n")
        f.write(f"- 规则：`{rec['rule']}` 级别：**{rec['sev']}**\n")
        f.write(f"- 判定：{rec['detail']}\n")
        if rec.get("snippet"):
            f.write(f"\n```\n{rec['snippet']}\n```\n")
        f.write(f"\n## 可直接复制给该 AI 的警示\n\n{paste}\n")
    return name


def watch(interval=20):
    base = load_base()
    print(f"watch start, interval={interval}s, base={len(base)} files", flush=True)
    cycle = 0
    while True:
        cycle += 1
        try:
            targets = diff_new(base)
            if targets:
                before = count_findings()
                for p, rel, st in targets:
                    scan_file(p, rel)
                after = count_findings()
                with open(EVENTS, "a", encoding="utf-8") as f:
                    for p, rel, st in targets:
                        f.write(json.dumps({"ts": now(), "file": rel, "size": st.st_size}, ensure_ascii=False) + "\n")
                if after > before:
                    recs = []
                    with open(FINDINGS, "r", encoding="utf-8-sig") as f:
                        for x in f:
                            r = json.loads(x)
                            if r.get("sev") in ("HIGH", "MED") and time.time() - r["ts"] < 120:
                                recs.append(r)
                    for r in recs[-5:]:
                        write_alert(r)
                    print(f"[{now()}] {len(targets)} changed, +{after-before} findings", flush=True)
                else:
                    print(f"[{now()}] {len(targets)} changed (clean)", flush=True)
                # 全量刷新基线
                base = {}
                for p2, st2 in walk_files():
                    base[os.path.relpath(p2, ROOT)] = {"m": int(st2.st_mtime), "s": st2.st_size}
                with open(BASE, "w", encoding="utf-8") as f:
                    json.dump(base, f, ensure_ascii=False)
            # 每 4 个周期(约1分钟)检查一次会话里的“声称”
            if cycle % 4 == 0:
                try:
                    crs = check_session_claims()
                    for r in crs:
                        if r["sev"] in ("HIGH", "MED"):
                            print(f"[{now()}] SESSION CLAIM {r['sid']} {r['sev']}: {r['detail']}", flush=True)
                except Exception as e:
                    print(f"claim check error: {e}", flush=True)
            # 每 20 个周期(约5分钟)核对一次大屏画面来源
            if cycle % 20 == 0:
                try:
                    for sev, rule, detail in check_image_provenance():
                        add_finding(sev, rule, "bigscreen\\server.py", detail)
                        print(f"[{now()}] {rule} {sev}: {detail}", flush=True)
                except Exception as e:
                    print(f"provenance check error: {e}", flush=True)
            time.sleep(interval)
        except KeyboardInterrupt:
            print("watch stop", flush=True)
            return
        except Exception as e:
            print(f"watch error: {e}", flush=True)
            time.sleep(5)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "help"
    if cmd == "snapshot":
        snapshot()
    elif cmd == "scan":
        scan()
    elif cmd == "watch":
        watch(int(sys.argv[2]) if len(sys.argv) > 2 else 20)
    elif cmd == "sessions":
        dump_sessions()
    elif cmd == "verify":
        verify()
    elif cmd == "report":
        report()
    else:
        print(__doc__)
