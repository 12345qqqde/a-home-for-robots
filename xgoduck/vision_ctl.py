"""鸭子视觉引导机械臂：模板匹配锁定夹爪 logo -> 比例控制小步 jog -> 收敛。

教训（2026-12-06 现场标定）：
  * 这个机位视野窄，J1/J2 每度在画面里只移动约 0.003~0.005，2° 步长低于检测噪声，
    所以必须用比例控制（误差大时一步 6~8°），不能固定 2°。
  * 画面里有多个红色物体，取「最大红块」会跳到别的物体上；用模板匹配跟踪首帧锁定的
    logo 才稳。
  * VLM 适合描述场景/兜底，不适合在杂乱画面里做亚像素定位。

用法：
  python3 vision_ctl.py "让机械臂朝画面中间移动一点点"
  from vision_ctl import visual_control, vision_intent
"""
import base64
import json
import os
import re
import time
import urllib.error
import urllib.request

DUCK = os.environ.get("DUCK_HOST", "172.20.10.6")
BASE_URL = "http://%s:9528" % DUCK

TARGET_X, TARGET_Y = 0.5, 0.45
TOL = 0.05
GAIN = 45.0        # 每单位归一化误差对应的角度
MAX_DEG = 8.0      # 单步上限
SETTLE_S = 0.9
MAX_STEPS = 5


# ---------------- 取帧 ----------------

def _post(path, body=None):
    data = json.dumps(body or {}).encode()
    req = urllib.request.Request(BASE_URL + path, data=data, method="POST",
                                 headers={"Content-Type": "application/json", "X-Device-Test": "1"})
    try:
        return urllib.request.urlopen(req, timeout=8).status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return None


def _camera_status():
    try:
        d = json.loads(urllib.request.urlopen(BASE_URL + "/api/status", timeout=8).read())
        return d.get("camera", {}) or {}
    except Exception:
        return {}


def ensure_camera(timeout=12.0):
    c = _camera_status()
    if c.get("running") and c.get("ready"):
        return True
    _post("/api/camera/start")
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(0.5)
        c = _camera_status()
        if c.get("running") and c.get("ready"):
            return True
    return False


def grab_frame(retries=5, wait=0.7):
    if not ensure_camera():
        raise RuntimeError("摄像头起不来")
    last = None
    for _ in range(retries):
        try:
            return urllib.request.urlopen(BASE_URL + "/api/camera/frame", timeout=10).read()
        except Exception as e:
            last = e
            time.sleep(wait)
    raise RuntimeError("取帧失败: %r" % (last,))


def decode(jpg):
    import cv2
    import numpy as np
    return cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)


# ---------------- logo 检测 / 跟踪 ----------------

def _red_blobs(img):
    import cv2
    import numpy as np
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m = cv2.bitwise_or(cv2.inRange(hsv, (0, 105, 55), (13, 255, 255)),
                       cv2.inRange(hsv, (166, 105, 55), (180, 255, 255)))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, st, cen = cv2.connectedComponentsWithStats(m, 8)
    H, W = m.shape
    out = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a >= 100:
            out.append({"x": cen[i][0] / W, "y": cen[i][1] / H, "area": int(a),
                        "box": (int(x), int(y), int(w), int(h))})
    return out


class LogoTracker:
    """首帧用红色块锁定 logo 并建模板，之后用模板匹配跟踪。"""

    def __init__(self):
        self.tpl = None
        self.pos = None
        self.area = None

    def lock(self, img):
        import cv2
        H, W = img.shape[:2]
        cands = [b for b in _red_blobs(img) if 100 <= b["area"] <= 6000]
        if not cands:
            return None
        # 优先离画面中心近、面积适中的块
        b = min(cands, key=lambda z: (z["x"] - 0.5) ** 2 + (z["y"] - TARGET_Y) ** 2)
        x, y, w, h = b["box"]
        pad = max(4, int(max(w, h) * 0.6))
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
        self.tpl = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        self.pos = (b["x"], b["y"])
        self.area = b["area"]
        return self.pos

    def lock_at(self, img, blob):
        """用外部给定的红色块建模板（运动识别用）。"""
        import cv2
        H, W = img.shape[:2]
        x, y, w, h = blob["box"]
        pad = max(6, int(max(w, h) * 0.8))
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
        if x1 - x0 < 8 or y1 - y0 < 8:
            return None
        self.tpl = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        self.pos = (blob["x"], blob["y"])
        self.area = blob["area"]
        return self.pos

    def track(self, img):
        import cv2
        if self.tpl is None or self.pos is None:
            return self.lock(img)
        H, W = img.shape[:2]
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        res = cv2.matchTemplate(g, self.tpl, cv2.TM_CCOEFF_NORMED)
        _, score, _, loc = cv2.minMaxLoc(res)
        if score < 0.35:
            return None  # 丢失，不猜
        th, tw = self.tpl.shape[:2]
        cx = (loc[0] + tw / 2.0) / W
        cy = (loc[1] + th / 2.0) / H
        self.pos = (cx, cy)
        return self.pos


def identify_by_motion(verbose=True):
    """点一下 J1（不动就换 J2），看哪个红块跟着动 -> 那个才是夹爪上的 logo。

    返回 (img_after, blob_after, joint, sign)：sign=+1 表示该关节增大->红块往右/下走。
    """
    import arm_ctl
    import math

    def shot():
        img = decode(grab_frame())
        return img, _red_blobs(img)

    for joint in (1, 2):
        imgA, bsA = shot()
        try:
            arm_ctl.run_json({"action": "jog", "joint": joint, "deg": 4, "limit": 5})
        except Exception:
            continue
        time.sleep(SETTLE_S)
        imgB, bsB = shot()
        best = None
        for a in bsA:
            for b in bsB:
                if not (0.4 <= b["area"] / max(1, a["area"]) <= 2.5):
                    continue
                if not (0.08 <= a["x"] <= 0.92 and 0.08 <= a["y"] <= 0.92):
                    continue
                d = math.hypot(a["x"] - b["x"], a["y"] - b["y"])
                # 4° 点动的合理位移范围，超过 0.3 基本是跨物体误配
                if 0.02 < d < 0.30 and (best is None or d > best[0]):
                    best = (d, a, b)
        if best:
            d, a, b = best
            sign = 1.0 if (b["x"] - a["x"]) >= 0 else -1.0
            if joint == 2:
                sign = 1.0 if (b["y"] - a["y"]) >= 0 else -1.0
            if verbose:
                print("[vision] 运动识别: J%d +4° -> 红块 (%.3f,%.3f)->(%.3f,%.3f) 位移%.3f" %
                      (joint, a["x"], a["y"], b["x"], b["y"], d), flush=True)
            return imgB, b, joint, sign
        if verbose:
            print("[vision] J%d +4° 后没抓到移动的红块" % joint, flush=True)
    return None, None, None, None


# ---------------- VLM（只在需要描述/兜底时用） ----------------

def vlm(jpg_bytes, prompt, max_tokens=200, timeout=45):
    key = os.environ.get("ARK_API_KEY") or os.environ.get("LLM_API_KEY", "")
    if not key:
        raise RuntimeError("没有视觉模型 key（ARK_API_KEY / LLM_API_KEY）")
    base = os.environ.get("ARK_BASE") or os.environ.get("LLM_BASE") or "https://ark.cn-beijing.volces.com/api/v3"
    model = os.environ.get("ARK_MODEL") or os.environ.get("LLM_MODEL") or "doubao-seed-1-6-flash-250715"
    b64 = base64.b64encode(jpg_bytes).decode()
    body = {
        "model": model,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
        ]}],
        "temperature": 0.0,
        "max_tokens": max_tokens,
    }
    req = urllib.request.Request(base.rstrip("/") + "/chat/completions",
                                 data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + key})
    r = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    return r["choices"][0]["message"]["content"]


def _parse_json(text):
    for m in re.finditer(r"\{[^{}]*\}", text or "", re.S):
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue
    return None


# ---------------- 语义预设 ----------------

PRESETS = [
    (r"(打招呼|挥手|招个手|打个招呼)", {"action": "greet"}),
    (r"(跳舞|跳个舞|扭两下)", {"action": "dance"}),
    (r"(举起来|举向|举高|站起|立起|竖直向上)", {"action": "up"}),
    (r"(回零|收拢|归位)", {"action": "home"}),
    (r"(面向鸭子|对着鸭子|朝鸭子)", {"action": "duck_pose"}),
    (r"(报一下角度|现在多少度|角度是)", {"action": "status"}),
]


def _preset(intent):
    for pat, cmd in PRESETS:
        if re.search(pat, intent):
            return cmd
    return None


def _jog(joint, deg):
    import arm_ctl
    deg = max(-MAX_DEG, min(MAX_DEG, float(deg)))
    if abs(deg) < 0.8:
        return None
    return arm_ctl.run_json({"action": "jog", "joint": joint,
                             "deg": round(deg, 1), "limit": MAX_DEG + 1})


# ---------------- 比例控制闭环 ----------------

def visual_control(intent, max_steps=MAX_STEPS, verbose=True):
    """看 logo 位置 -> 按误差算角度（比例控制）-> 执行 -> 再看。返回话术。"""
    import arm_ctl

    pre = _preset(intent)
    if pre is not None:
        try:
            return arm_ctl.run_json(pre) or "做完了。"
        except Exception as e:  # noqa: BLE001
            return "没执行成（%s）。" % str(e)[:30]

    tracker = LogoTracker()
    pos = None
    sign = {1: +1.0, 2: +1.0}
    try:
        img, blob, joint_seen, sign_seen = identify_by_motion(verbose=verbose)
        if blob:
            pos = tracker.lock_at(img, blob)
            if joint_seen in sign and sign_seen is not None:
                sign[joint_seen] = sign_seen
    except Exception as e:  # noqa: BLE001
        if verbose:
            print("[vision] 运动识别失败: %r" % (e,), flush=True)
    if not pos:
        # 兜底：静止画面直接锁定中间的红色块
        for _try in range(3):
            pos = tracker.track(decode(grab_frame()))
            if pos:
                break
            time.sleep(0.7)
    if not pos:
        return "画面里没找到夹爪上的红 logo，先不动。"

    said = []  # sign: +1 = 该关节增大 -> 画面里往右/往下
    for step in range(1, max_steps + 1):
        ex, ey = pos[0] - TARGET_X, pos[1] - TARGET_Y
        if verbose:
            print("[vision] 第%d步 logo=(%.3f,%.3f) 误差=(%+.3f,%+.3f)" %
                  (step, pos[0], pos[1], ex, ey), flush=True)
        if abs(ex) <= TOL and abs(ey) <= TOL:
            said.append("对准画面中间了。")
            break
        if abs(ex) >= abs(ey):
            joint, delta = 1, -ex * GAIN * sign[1]
        else:
            joint, delta = 2, -ey * GAIN * sign[2]
        delta = max(-MAX_DEG, min(MAX_DEG, delta))
        if verbose:
            print("[vision]   -> J%d %+.1f°" % (joint, delta), flush=True)
        try:
            spoken = _jog(joint, delta)
        except Exception as e:  # noqa: BLE001
            return "第%d步没执行成（%s）。" % (step, str(e)[:30])
        if spoken:
            said.append(spoken)
        time.sleep(SETTLE_S)
        pos2 = tracker.track(decode(grab_frame()))
        if not pos2:
            return "动完跟丢了，先停在这。"
        err2 = abs(pos2[0] - TARGET_X) + abs(pos2[1] - TARGET_Y)
        err1 = abs(ex) + abs(ey)
        if verbose:
            print("[vision]   实际位移 (%.3f,%.3f) 误差 %.3f -> %.3f" %
                  (pos2[0] - pos[0], pos2[1] - pos[1], err1, err2), flush=True)
        if err2 > err1:
            sign[joint] *= -1.0
            try:
                _jog(joint, -delta)
            except Exception:
                pass
            time.sleep(SETTLE_S)
            pos = tracker.track(decode(grab_frame())) or pos2
            if verbose:
                print("[vision]   方向反了，已回退，下轮反向", flush=True)
            continue
        pos = pos2
    else:
        said.append("走了%d步，先停在这。" % max_steps)
    if pos:
        said.append("最后位置 %.2f,%.2f。" % pos)
    return " ".join(dict.fromkeys(said)) or "动完了。"


def vision_intent(text):
    t = (text or "").strip()
    if not t:
        return False
    return bool(re.search(r"(看着|视觉|眼睛|摄像头|画面|图像|拍一下|看一眼|logo|看到我|朝我|对着我|中间)", t))


if __name__ == "__main__":
    import sys
    intent = " ".join(sys.argv[1:]) or "看看机械臂在哪，朝画面中间动一点"
    t0 = time.time()
    print("[vision] 意图:", intent)
    print("[vision] 结果:", visual_control(intent))
    print("[vision] 总耗时 %.2fs" % (time.time() - t0))