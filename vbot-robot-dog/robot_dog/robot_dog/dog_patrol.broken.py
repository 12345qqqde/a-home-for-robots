#!/usr/bin/env python3
"""鐪熸満鑷富宸￠€诲ぇ鑴?鈥斺€?璺戝湪鏈?LLM 缃戠粶鐨勬満鍣ㄤ笂锛堢瑪璁版湰/S600锛夈€?
鏋舵瀯锛?    澶ц剳锛堟湰杩涚▼锛?             韬綋锛堢嫍涓婄殑 dog_collector.py锛?    鈹溾攢 璇荤湡鏈虹姸鎬? 鈫愨攢鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€  /api/state锛堜綅濮?闆疯揪/杩愬姩鐘舵€?鐢垫睜锛?    鈹溾攢 鎷嶄竴寮犵涓€浜虹О鍥?鈫愨攢鈹€鈹€鈹€鈹€鈹€ /api/left.jpg
    鈹溾攢 瀹夊叏鐩戠潱鍣紙纭鍒欙紝鏈夊惁鍐虫潈锛?    鈹溾攢 GPT-6.1-sol 鐪嬪浘鍐崇瓥
    鈹斺攢 涓嬪彂鍔ㄤ綔    鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈹€鈫? /api/action锛堝畼鏂?aorta action send 涓ゆ寮忥級

瀹夊叏鍗忚锛圠LM 鏃犳潈瑕嗙洊锛夛細
    1. 姣忔鍔ㄤ綔鍓嶉噸鏂拌闆疯揪锛岀畻 8 鎵囧尯鍑€绌?    2. 鐩爣鏂瑰悜鍑€绌?< SAFE_DIST 鈫?鍚﹀喅锛屾敼鍘熷湴杞悜鎴栧仠姝?    3. 鍗曟骞崇Щ 鈮?MAX_STEP锛岃浆鍚?鈮?MAX_TURN锛堝畼鏂逛笂闄?1.5m / 0.8rad锛?    4. 濮挎€佷笉鏄?STANDING / 鍏呯數涓?/ 闆疯揪鏃犳暟鎹?鈫?绔嬪嵆鍋滄
    5. 鍔ㄤ綔鍚庡娴嬶細鍑€绌洪闄?< EMERGENCY 鈫?鍙戝畼鏂?stop
    6. 鍏ㄧ▼璁板綍锛歀LM 鎺ㄧ悊 / 瀹夊叏鍒ゅ畾 / 鎵ц缁撴灉 / 浣嶇Щ
"""
from __future__ import annotations

import argparse
import base64
import json
import math
import os
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

try:
    import dog_map as DMap
except Exception:  # 鍏佽浠庡埆鐨勭洰褰曞惎鍔ㄦ椂 import
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import dog_map as DMap

DOG = os.environ.get("DOG_URL", "http://127.0.0.1:8766")
LLM_KEY = os.environ.get("OPENDEV_KEY", "")
LLM_BASE = os.environ.get("LLM_ENDPOINT", "https://api.openai-next.com/v1")
LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-6.1-sol")
CURL = "curl.exe" if os.name == "nt" else "curl"

# ---------------- 瀹夊叏鍙傛暟锛圠LM 涓嶅彲鏀癸級----------------
SAFE_DIST = 0.55        # 鐩爣鏂瑰悜鍑€绌轰笅闄愶紙绫筹級
CAUTION_DIST = 0.80     # 璋ㄦ厧璺濈
EMERGENCY = 0.32        # 绱ф€ュ仠姝㈤槇鍊?EMERGENCY_FRONT = 0.22  # 杩愬姩鏂瑰悜绱ф€ラ槇鍊硷紙渚у悗鏂硅创杩戜笉鎵撴柇鍘熷湴鎵锛?MAX_STEP = 0.60         # 鍗曟骞崇Щ涓婇檺锛堝畼鏂逛笂闄?1.5m锛?MAX_TURN = 0.60         # 鍗曟杞悜涓婇檺锛堝畼鏂逛笂闄?0.8rad锛?MAX_STEPS = 40          # 涓€娆″贰閫绘渶澶氭鏁?MOVE_WINDOW = 5.0       # 姣忔鎵ц瑙傚療绐楀彛锛堢锛夛細5 绉掔湅涓€娆＄粨鏋滐紝涓嶅仛 60 绉掔┖绛?NO_LLM = os.environ.get("DOG_NO_LLM", "") == "1"  # =1 鏃惰烦杩?GPT锛岀函瑙勫垝璺戯紙鏂綉/婕旂ず鍏滃簳锛?
# 瀹樻柟 BaseActionMethod 鏋氫妇蹇呴』閫佹暟瀛楋紝瀛楃涓蹭細琚綋鎴愭湭鐭ユ灇涓撅紙瀹炴祴锛?TASK_ENUM = {"ROTATE": 0, "FORWARD": 1, "BACK": 2, "MOVE_BACKWARD": 2,
             "LEFT": 3, "RIGHT": 4, "NAVIGATE_TO": 5, "HEAD": 6}

SECTORS = ["姝ｅ墠", "宸﹀墠", "宸?, "宸﹀悗", "姝ｅ悗", "鍙冲悗", "鍙?, "鍙冲墠"]
DIR2SECTOR = {"forward": 0, "left": 2, "back": 4, "right": 6}

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_get(path, timeout=12):
    return json.loads(OPENER.open(DOG + path, timeout=timeout).read())


def http_post(path, body, timeout=60):
    r = urllib.request.Request(DOG + path, data=json.dumps(body).encode(),
                               method="POST",
                               headers={"Content-Type": "application/json"})
    return json.loads(OPENER.open(r, timeout=timeout).read())


def http_get_bytes(path, timeout=12):
    return OPENER.open(DOG + path, timeout=timeout).read()


def state_get(tries=4, timeout=14):
    """鍙栫嫍鐘舵€侊紝鐬椂瓒呮椂/鏂繛鑷姩閲嶈瘯銆?
    鐪熸満涓?collector 鍋跺皵琚?aorta 瀛愯繘绋嬫嫋浣?>12s锛屽師鏉ヤ竴娆¤秴鏃跺氨鎶婃暣杞贰閫绘墦姝?    锛堝疄娴?step=2 鏃?TimeoutError 鐩存帴缁撴潫锛夈€傝繖閲岄噸璇曞苟鍦ㄥ交搴曞け璐ユ椂鎶涙渶鍚庝竴涓敊銆?    """
    last = None
    for k in range(tries):
        try:
            return http_get("/api/brief", timeout=timeout)
        except Exception as e:
            last = e
            if k < tries - 1:
                time.sleep(0.8 + 0.7 * k)
    raise last


# ---------------- 瀹夊叏鐩戠潱鍣?----------------
def sector_clearance(lidar, z_lo=-0.15, z_hi=0.60):
    """8 鎵囧尯鏈€杩戣窛绂伙紙鏈哄櫒浜哄潗鏍囩郴锛歺 鍓?y 宸︼級銆?""
    out = []
    for i in range(8):
        a0 = -math.pi / 8 + i * math.pi / 4
        a1 = a0 + math.pi / 4
        ds = []
        for p in lidar:
            if p[2] < z_lo or p[2] > z_hi:
                continue
            ang = math.atan2(p[1], p[0])
            if a0 <= ang < a1:
                ds.append(p[3])
        out.append(min(ds) if ds else None)
    return out


def safety_check(state, direction):
    """杩斿洖 (allow, reason, clearance)銆傜敤缁撴瀯鍖栧瓧娈碉紝涓嶉潬瀛楃涓插尮閰嶃€?""
    loco = state.get("locomotion") or {}
    posture = loco.get("posture")
    if posture != "STANDING":
        return False, f"濮挎€?{posture}锛岀姝㈣繍鍔?, None
    bms = state.get("bms") or {}
    if bms.get("charging") is True:
        return False, "鍏呯數涓紝瀹樻柟 RCP 绂佹杩愬姩", None
    lidar = state.get("lidar") or []
    if not lidar:
        return False, "闆疯揪鏃犳暟鎹紝涓嶅仛鐩插姩", None
    cl = sector_clearance(lidar)
    idx = DIR2SECTOR.get(direction, 0)
    c = cl[idx]
    if c is None:
        return False, f"{SECTORS[idx]} 鏃犲洖娉紙鐩插尯锛夛紝涓嶅仛鐩插姩", None
    if c < EMERGENCY:
        return False, f"{SECTORS[idx]} 鍑€绌?{c:.2f}m < 绱ф€ラ槇鍊?{EMERGENCY}m", c
    if c < SAFE_DIST:
        # 瀹ゅ唴绐勯€氶亾锛氫笉纭棷锛屼絾鍏佽璐寸潃闅滅浣庨€熷皬姝ヨ瘯鎺紙姝ラ暱鐢卞噣绌哄弽鎺級
        return True, (f"{SECTORS[idx]} 鍑€绌?{c:.2f}m < {SAFE_DIST}m锛?
                      f"绐勯€氶亾浣庨€熻瘯鎺紝姝ラ暱涓婇檺 {max(0.12, c - 0.25):.2f}m"), c
    return True, f"{SECTORS[idx]} 鍑€绌?{c:.2f}m 閫氳繃", c


def emergency_check(state, direction=None):
    """鍔ㄤ綔鍚庡娴嬶細鍙湅杩愬姩鏂瑰悜锛堝師鍦拌浆鍚戝彧鐪嬪墠鏂逛笁鎵囧尯锛夛紝
    渚у悗鏂硅创杩戦殰纰嶄笉璇ユ墦鏂師鍦版壂瑙嗐€?""
    lidar = state.get("lidar") or []
    if not lidar:
        return True, "闆疯揪鏃犲洖娉?
    cl = sector_clearance(lidar)
    if direction in ("turn_left", "turn_right", "forward", None):
        idxs = [0, 1, 7]
    else:
        idxs = [DIR2SECTOR.get(direction, 0)]
    vals = [cl[i] for i in idxs if cl[i] is not None]
    if not vals:
        return False, "杩愬姩鏂瑰悜鏃犲洖娉紝鏆備笉鍒ゅ畾"
    m = min(vals)
    if m < EMERGENCY_FRONT:
        return True, f"杩愬姩鏂瑰悜鏈€杩戦殰纰?{m:.2f}m < {EMERGENCY_FRONT}m"
    return False, f"杩愬姩鏂瑰悜鏈€杩戦殰纰?{m:.2f}m 姝ｅ父"


# ---------------- 瀹樻柟鍔ㄤ綔鏋勯€?----------------
BASE_ACTION = {"FORWARD": "base_action.MOVE_FORWARD",
               "BACK": "base_action.MOVE_BACKWARD",
               "BACKWARD": "base_action.MOVE_BACKWARD",
               "LEFT": "base_action.MOVE_LEFT",
               "RIGHT": "base_action.MOVE_RIGHT"}


def move_goal(direction, dist):
    """瀹樻柟 atom/move_param.json 棰勮锛堝疄娴嬪彲椹卞姩鑵匡細input_type 鐢ㄥ瓧绗︿覆
    DagPresetRef锛宐ase_action_task 鐢?base_action.XXX 瀛楃涓诧級銆?""
    d = max(0.05, min(MAX_STEP, abs(float(dist))))
    tid = f"move_{int(time.time()*1000)}"
    return {
        "source": "robot_dog", "input_type": "DagPresetRef",
        "input": {"relative_path": "atom/move_param.json",
                  "template_args": [
                      {"name": "task_id", "value_json": json.dumps(tid)},
                      {"name": "base_action_task",
                       "value_json": json.dumps(BASE_ACTION[direction.upper()])},
                      {"name": "distance_m", "value_json": json.dumps(d)},
                      {"name": "tts", "value_json": json.dumps("confirm")},
                  ]}}


def turn_goal(angle):
    """瀹樻柟 atom/rotate_param.json 棰勮銆傛鏁?閫嗘椂閽堛€?""
    a = max(-MAX_TURN, min(MAX_TURN, float(angle)))
    tid = f"turn_{int(time.time()*1000)}"
    return {
        "source": "robot_dog", "input_type": "DagPresetRef",
        "input": {"relative_path": "atom/rotate_param.json",
                  "template_args": [
                      {"name": "task_id", "value_json": json.dumps(tid)},
                      {"name": "angle_rad", "value_json": json.dumps(a)},
                      {"name": "tts", "value_json": json.dumps("confirm")},
                  ]}}


# ---------------- LLM锛坈url 璧扮綉鍏筹細urllib 瀵硅绔偣琚?SSL 鎷︽埅锛?---------------
LLM_TIMINGS = []          # 鏈€杩戣嫢骞叉璋冪敤鑰楁椂锛堢锛夛紝渚涚洃鎺?璋冧紭
_TRANSIENT_RC = {6, 7, 18, 28, 35, 52, 55, 56}   # DNS/杩炴帴/SSL/瓒呮椂/绌哄洖澶?recv


def _curl_chat(body, timeout=120, tries=3):
    tmp = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "_llm_req.json")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(body, fh, ensure_ascii=False)
    last = None
    for k in range(tries):
        t0 = time.time()
        r = subprocess.run(
            [CURL, "-s", "-m", str(timeout), "-A", "roborsi/1.0",
             "--connect-timeout", "15",
             "-H", "Content-Type: application/json",
             "-H", f"Authorization: Bearer {LLM_KEY}",
             "--data-binary", f"@{tmp}",
             LLM_BASE.rstrip("/") + "/chat/completions"],
            capture_output=True)
        dt = time.time() - t0
        LLM_TIMINGS.append(round(dt, 2))
        del LLM_TIMINGS[:-20]
        if r.returncode == 0:
            try:
                return json.loads(r.stdout.decode("utf-8"))
            except Exception as e:
                last = f"bad json after {dt:.1f}s: {r.stdout[:160]!r}"
        else:
            last = f"curl rc={r.returncode}: {r.stderr[-200:]!r}"
            if r.returncode not in _TRANSIENT_RC:
                break
        if k < tries - 1:
            time.sleep(1.0 + k)          # 鐬椂缃戠粶閿欒閫€閬块噸璇?    raise RuntimeError(last or "curl failed")


def llm_decide(obs, history, image_b64=None, mode="patrol", map_b64=None):
    actions = (
        "鍙敤鍔ㄤ綔锛圝SON锛夛細\n"
        '  {"why":"鎺ㄧ悊","action":"forward","dist":0.5}\n'
        '  {"why":"鎺ㄧ悊","action":"left","dist":0.4}\n'
        '  {"why":"鎺ㄧ悊","action":"right","dist":0.4}\n'
        '  {"why":"鎺ㄧ悊","action":"back","dist":0.3}\n'
        '  {"why":"鎺ㄧ悊","action":"turn_left","angle":0.5}\n'
        '  {"why":"鎺ㄧ悊","action":"turn_right","angle":0.5}\n'
        '  {"why":"鎺ㄧ悊","action":"stop","done":true}\n\n'
    )
    if mode == "door":
        sys_prompt = (
            "浣犳槸 Vbot 鏈哄櫒鐙楃殑鎵鹃棬鍐崇瓥澶ц剳銆備换鍔★細鍦ㄨ繖闂村眿瀛愰噷鎵惧埌鍙互鍑哄幓鐨勯棬"
            "锛堟埧闂撮棬/鐜荤拑闂?鍑哄彛/闂ㄦ礊/璧板粖寮€鍙ｉ兘绠楋級锛屽苟璧板埌闂ㄥ墠銆俓n\n"
            "姣忎竴姝ラ兘蹇呴』鍏堝湪 JSON 閲屾姤鍛婇棬鐨勮娴嬶細\n"
            '  "door":{"seen":true,"bearing_deg":-25,"dist_m":2.4,'
            '"kind":"鐜荤拑闂?,"note":"宸﹀墠鏂圭櫧鑹查棬妗?}\n'
            "bearing_deg 浠ョ敾闈㈡涓负 0锛屽乏璐熷彸姝ｏ紱鐪嬩笉瑙侀棬灏?seen:false銆俓n\n"
            + actions +
            "瑙勫垯锛歕n"
            "1. 鐪嬭闂細鍏堢敤 turn_left/turn_right 鎶婇棬杞埌鐢婚潰姝ｄ腑锛坆earing 缁濆鍊?15锛夛紝"
            "鍐?forward 鎺ヨ繎锛涙瘡姝?dist鈮?.5\n"
            "2. 娌＄湅瑙侀棬锛氭湞闆疯揪鍑€绌烘渶澶х殑鏂瑰悜鎺㈢储锛屼紭鍏堝師鍦拌浆鍚戞壂瑙嗭紙angle 0.4~0.6锛夛紝"
            "涓嶈杩炵画鍓嶈繘鎾炲\n"
            "3. 闂ㄥ湪鍑€绌哄皬鐨勬柟鍚戜篃瑕佹姤鍛婏紝浣嗗厛鐢ㄥ皬姝ワ紙0.2~0.3锛夎瘯鎺紝缁濅笉纭棷\n"
            "4. 璧板埌闂ㄥ墠绾?0.5~0.8 绫炽€侀棬鍦ㄦ鍓嶆柟鏃惰緭鍑?"
            '{"why":"宸插埌闂ㄥ墠","action":"stop","done":true,"door":{...}}\n'
            "5. 鏈変汉鎸¤矾灏辩粫寮€鎴栧師鍦扮瓑寰呰浆鍚戯紝涓嶈鎾炰汉\n"
            "6. **涓嶈鍘熷湴鎵撹浆**锛氬鏋滃凡缁忕疮璁¤浆杩囩害涓€鍦堬紙360掳锛夎繕娌＄湅鍒伴棬锛?
            "蹇呴』鏈濆噣绌衡墺0.5m 涓旇繕娌″幓杩囩殑鏂瑰悜璧板嚭鍘?0.4~0.6m锛屾崲涓€涓尯鍩熺户缁壘锛?
            "灞嬪瓙澶у氨瑕佷竴涓尯鍩熶竴涓尯鍩熷線澶栬蛋锛岀洿鍒版壘鍒伴棬\n"
            "7. dist鈮?.6锛宎ngle鈮?.6锛涘彧杈撳嚭涓€涓?JSON锛屼笉瑕佸浣欐枃瀛?
        )
    else:
        sys_prompt = (
            "浣犳槸 Vbot 鏈哄櫒鐙楃殑鑷富宸￠€诲喅绛栧ぇ鑴戙€備綘鍙兘閫氳繃涓嬮潰鐨勫姩浣滄帶鍒舵満鍣ㄧ嫍锛?
            "鎵€鏈夊姩浣滈兘浼氳瀹夊叏鐩戠潱鍣ㄥ鏍革紝鍙兘琚惁鍐炽€俓n\n"
            + actions +
            "瑙勫垯锛歕n"
            "1. 鐩爣鏄嚜涓诲贰閫伙細瑕嗙洊鏇村鍖哄煙锛屼紭鍏堣蛋鍚戦浄杈惧噣绌哄ぇ銆佺敾闈㈠紑闃旂殑鏂瑰悜\n"
            "2. 鍓嶆柟闅滅锛堟瀛?妗屽瓙/绾跨紗/灞曞彴锛夊氨杞悜锛屼笉瑕佺‖闂紱浣庨€熷皬蹇冮€氳繃\n"
            "3. 鍔ㄤ綔骞呭害鍙互澶т竴浜涳紝浣?dist 涓嶈瓒呰繃 0.6锛宎ngle 涓嶈瓒呰繃 0.6\n"
            "4. 鏈変汉闈犺繎銆佺幆澧冧笉瀹夊叏銆佹垨宸￠€荤洰鏍囪揪鎴愭椂杈撳嚭 stop\n"
            "5. 缁撳悎闆疯揪 8 鎵囧尯鍑€绌哄拰杩欏紶绗竴浜虹О鐓х墖鍒ゆ柇锛屽彧杈撳嚭涓€涓?JSON"
        )
    sys_prompt += (
        "\n\n鐜璁板繂锛堝繀椤讳娇鐢紝杩欐槸浣犱笉鎵撹浆鐨勫叧閿級锛歕n"
        "A. 瑙傛祴閲岀殑 env.ascii 鏄綘鍛ㄥ洿 18m 鐨勫瓧绗﹀湴鍥撅紝鍖楀湪涓婅タ鍦ㄥ乏锛?
        "@=浣犺嚜宸?. 鍙蛋 #=闅滅 ?=娌℃帰绱?* =鏈帰绱㈣竟鐣岋紱"
        "env.frontiers 鏄湭鎺㈢储鍖哄煙鐨勫潗鏍囧拰璺濈锛宔nv.explored_pct 鏄凡鎺㈢储姣斾緥銆俓n"
        "B. 浣犱細鏀跺埌绗簩寮犲浘锛堜刊瑙嗘爡鏍煎湴鍥撅級锛岄偅鏄綘鑷繁寤哄嚭鏉ュ苟璁颁笅鏉ョ殑鐜锛?
        "鐧藉彲璧般€侀粦闅滅銆佺伆鏈帰绱€佺传鍦堟槸寰呮帰绱㈣竟鐣屻€俓n"
        "C. 鍐崇瓥鍓嶅厛鍦ㄥ績閲屽仛涓変欢浜嬶細鈶犵湅 map 鍥?ascii 鍒ゆ柇鍝墖鍖哄煙宸茬粡璧拌繃銆佸摢鐗囩┖鐧斤紱"
        "鈶″鏋滃綋鍓嶅尯鍩熺殑鍙蛋绌洪棿宸茬粡琚綘璧板畬锛坒rontiers 閲岃繎澶勬病鏈夊彲閫夐」锛?
        "鎴?frontier 璺濈閮?>4m锛夛紝灏变笉瑕佸湪鍘熷湴杞紝鐩存帴鏈濇渶杩戠殑鍓嶆部 * 鎴栫┖鏃锋柟鍚戣蛋鍑哄幓锛?
        "鈶㈠鏋?env.recent_actions 鏄剧ず浣犳渶杩?3 姝ラ兘鏄悓涓€鏂瑰悜鐨勮浆鍚戯紝"
        "绂佹鍐嶈浆鍚岀被鏂瑰悜锛屾敼鎴愬墠杩?0.35~0.5m 鎴栨崲鍙︿竴渚ц浆鍚戙€俓n"
        "D. 浣犳嫢鏈夊叏閮ㄥ喅绛栨潈锛氭€庝箞璧般€佸線鍝帰绱綘璇翠簡绠楋紱"
        "鍙湁瀹夊叏鐩戠潱鍣紙鍑€绌轰笉瓒充細鍚﹀喅锛変細鎷︿綇鍗遍櫓鍔ㄤ綔銆俓n"
    )
    msgs = [{"role": "system", "content": sys_prompt}]
    for h in history[-6:]:
        msgs.append(h)
    obs_text = f"褰撳墠瑙傛祴锛歕n{json.dumps(obs, ensure_ascii=False)}\n\n璇峰喅绛栦笅涓€姝ャ€?
    parts = [{"type": "text", "text": obs_text}]
    if image_b64:
        parts.append({"type": "text", "text": "鍥? = 绗竴浜虹О鐩告満瀹炴椂鐢婚潰锛?})
        parts.append({"type": "image_url",
                      "image_url": {"url": "data:image/jpeg;base64," + image_b64}})
    if map_b64:
        parts.append({"type": "text", "text":
                      "鍥? = 浣犺嚜宸卞缓鍑烘潵骞惰浣忕殑淇鍗犳嵁鏍呮牸鍦板浘锛堜互鎺㈢収鐏腑澶负浣犺嚜宸憋級锛?
                      "鐧?鍙蛋銆侀粦=闅滅銆佺伆=杩樻病鎺㈢储杩囥€佽摑绾?鎴戝缓璁殑璺緞銆?
                      "绱壊鍦嗗湀=鏈帰绱㈢殑杈圭晫锛堝幓杩欎簺鍦版柟鎵嶈兘鎵╁ぇ鍦板浘锛夈€佺孩鍧?浣犲綋鍓嶆墍鍦ㄤ綅缃€?
                      "鍥? 鏄綘鐨勯暱鏈熻蹇嗭紝鐢ㄥ畠鍒ゆ柇鍝簺鍖哄煙璧拌繃浜嗐€佸摢浜涜繕娌¤蛋銆?})
        parts.append({"type": "image_url",
                      "image_url": {"url": "data:image/png;base64," + map_b64}})
    if len(parts) > 1:
        msgs.append({"role": "user", "content": parts})
    else:
        msgs.append({"role": "user", "content": obs_text})
    raw = _curl_chat({"model": LLM_MODEL, "messages": msgs,
                      "max_tokens": 400, "temperature": 0.2})
    txt = raw["choices"][0]["message"]["content"].strip()
    txt = txt.replace("```json", "").replace("```", "").strip()
    i, j = txt.find("{"), txt.rfind("}")
    return json.loads(txt[i:j + 1]), txt


# ---------------- 宸￠€?----------------
class Patrol:
    def __init__(self):
        self.lock = threading.Lock()
        self.log = []
        self.running = False
        self.stop_flag = False
        self.state = "idle"
        self.step = 0
        self.goal = ""
        self.sectors = []
        self.last_safety = ""
        self.vision = True
        self.mode = "patrol"
        self.door = None
        self.trace = []
        self.turn_streak = 0
        self.visited = set()
        self.scan_accum = 0.0
        self.forced_escape = False
        self.cell = None
        self.start_pose = None
        self.end_pose = None
        # ---- 寤哄浘 / 璁板繂 / 瑙勫垝锛堢敤鎴疯姹傜殑鍥涘眰鏋舵瀯锛?---
        self.map = DMap.OccupancyMap(res=0.05, size_m=26.0)
        self.map_calls = 0
        self.map_meta = {}
        self.plan_path = []
        self.plan_target = None
        self.planner = os.environ.get("DOG_PLANNER", "0") == "1"   # 榛樿鍏抽棴锛氬姩浣滃叏浜ょ粰 GPT
        self.acts = []
        self.map_dir = os.environ.get("DOG_MAP_DIR") or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "map_out")
        try:
            os.makedirs(self.map_dir, exist_ok=True)
            self.map.load(os.path.join(self.map_dir, "dog_map.npz"))
        except Exception:
            pass

    def add(self, role, **kw):
        if not kw.get("content"):
            if role == "result":
                p = kw.get("tool") or "?"
                ok = "鎴愬姛" if kw.get("ok") else "澶辫触"
                st = kw.get("status") or ""
                kw["content"] = "鎵ц %s 鈫?%s %s锛?ss锛屼綅绉?%sm锛?s" % (
                    p, ok, st, kw.get("secs", "?"), kw.get("moved", "?"),
                    (" " + str(kw.get("detail"))[-160:]) if kw.get("detail") else "")
            elif role == "step":
                q = kw.get("pose") or {}
                kw["content"] = "绗?%s 姝ュ畬鎴?路 浣嶅Э (%s, %s) yaw=%s" % (
                    kw.get("n", "?"), q.get("x", "?"), q.get("y", "?"), q.get("yaw", "?"))
        with self.lock:
            self.log.append({"t": round(time.time(), 1), "role": role, **kw})
            if len(self.log) > 160:
                self.log = self.log[-160:]

    def _explore(self, pose, cl):
        """鎵涓€鍦堟棤鐩爣锛氭寜 0.5m 鏍呮牸閫?鍑€绌哄 + 娌″幓杩?鐨勬柟鍚戣蛋鍑哄幓銆?""
        yaw = pose.get("yaw", 0.0)
        x = pose.get("x", 0.0)
        y = pose.get("y", 0.0)
        best = None
        for i in range(8):
            c = cl[i]
            if c is None or c < 0.45:
                continue
            th = math.radians(i * 45.0)
            tx = x + 0.7 * math.cos(yaw + th)
            ty = y + 0.7 * math.sin(yaw + th)
            cell = (round(tx / 0.5), round(ty / 0.5))
            score = (0 if cell in self.visited else 1, min(c, 1.6))
            if best is None or score > best[0]:
                best = (score, i, c)
        if not best:
            return None
        _, i, c = best
        if i == 0:
            a, d = "forward", 0.35
        elif i == 4:
            a, d = "back", 0.35
        elif i in (1, 2, 3):
            a, d = "left", 0.32
        else:
            a, d = "right", 0.32
        return {"why": (f"鍘熷湴鎵 {math.degrees(self.scan_accum):.0f}掳 鏈闂紝"
                        f"鍘粄SECTORS[i]}锛堝噣绌?{c:.2f}m锛夋柟鍚戞帰绱?),
                "action": a, "dist": d, "sector": i, "clearance": c}

    # ---------------- 寤哄浘 / 璁板繂 / 瑙勫垝 ----------------
    def _map_update(self, st):
        """鎶婂綋鍓?浣嶅Э + 闆疯揪鐐?骞惰繘鏍呮牸鍥撅紝骞剁淮鎶ゅ彲灞曠ず鐨勫湴鍥炬憳瑕併€?""
        pose = st.get("pose") or {}
        lidar = st.get("lidar") or []
        if pose and lidar:
            try:
                self.map.update(pose, lidar)
            except Exception as e:
                self.add("system", content=f"寤哄浘澶辫触 {type(e).__name__}: {e}")
        self.map_calls += 1
        if self.map_calls % 2 == 1:  # frontier 鎼滅储杈冭吹锛圔FS锛夛紝涓ゆ媿绠椾竴娆?            try:
                self._last_fr = self.map.frontiers(min_cells=10, max_frontiers=8)
            except Exception:
                self._last_fr = []
        fr = getattr(self, "_last_fr", [])   # 鍋舵暟鎷嶅鐢ㄤ笂娆＄粨鏋滐紝閬垮厤 GPT 鐪嬪埌"鏃犲墠娌?
        self.map_meta = {
            "known_cells": int(self.map.known().sum()),
            "occ_cells": int((self.map.grid > DMap.OCC_TH).sum()),
            "free_cells": int((self.map.grid < DMap.FREE_TH).sum()),
            "visited_cells": int(self.map.visited.sum()),
            "lidar_pts": len(lidar),
            "pose": {k: round(float(pose.get(k) or 0.0), 2) for k in ("x", "y", "yaw")} if pose else {},
            "frontiers": [{"x": round(f[0], 2), "y": round(f[1], 2), "size": f[2]} for f in fr],
            "plan_len": len(self.plan_path),
            "plan_target": self.plan_target,
            "ts": round(time.time(), 1),
        }
        if self.map_calls % 4 == 0:
            self._persist_map()
        return self.map_meta

    def _persist_map(self):
        """闀挎湡璁板繂钀界洏锛歅NG锛堢粰浜虹湅锛? JSON锛堢粰 GPT/闈㈡澘锛? NPZ锛堥噸鍚帴鐫€寤猴級銆?""
        try:
            self.map.save(os.path.join(self.map_dir, "dog_map.png"),
                          os.path.join(self.map_dir, "dog_map.json"),
                          os.path.join(self.map_dir, "dog_map.npz"))
        except Exception:
            pass

    def _plan_step(self, pose):
        """浠庡浘涓婇€変竴涓湭鎺㈢储杈圭晫锛孉* 鍑鸿矾寰勶紝杩斿洖娌胯矾寰勭殑涓嬩竴姝ュ姩浣溿€?""
        x = float(pose.get("x") or 0.0)
        y = float(pose.get("y") or 0.0)
        yaw = float(pose.get("yaw") or 0.0)
        try:
            fr = self.map.frontiers(min_cells=10, max_frontiers=8)
        except Exception:
            fr = []
        best = None
        best_path = None
        for (wx, wy, size) in fr:
            d = math.hypot(wx - x, wy - y)
            if d < 0.8 or d > 12.0:
                continue
            path = self.map.plan((x, y), (wx, wy), inflate=2)
            if not path or len(path) < 2:
                continue
            score = size / (d + 2.0)
            if best is None or score > best[0]:
                best = (score, wx, wy, size, d)
                best_path = path
        if best is None:
            with self.lock:
                self.plan_path = []
                self.plan_target = None
            return None
        _, wx, wy, size, d = best
        with self.lock:
            self.plan_path = [(round(px, 2), round(py, 2)) for px, py in best_path[:60]]
            self.plan_target = [round(wx, 2), round(wy, 2)]
        wp = (wx, wy)
        for (px, py) in best_path[1:]:
            if math.hypot(px - x, py - y) >= 0.6:
                wp = (px, py)
                break
        dx, dy = wp[0] - x, wp[1] - y
        want = math.atan2(dy, dx)
        err = math.atan2(math.sin(want - yaw), math.cos(want - yaw))
        tk = f"({wx:.1f}, {wy:.1f})"
        if abs(err) > 0.35:
            return {"action": "turn_left" if err > 0 else "turn_right",
                    "angle": round(min(MAX_TURN, abs(err)), 3),
                    "why": (f"瑙勫垝锛氬墠寰€鏈帰绱㈣竟鐣寋tk}锛坽size}鏍?/ {d:.1f}m锛夛紝"
                            f"鍏堣浆鍚?{math.degrees(err):+.0f}掳 瀵瑰噯 A* 璺緞"),
                    "sector": 0, "clearance": None,
                    "target": [round(wx, 2), round(wy, 2)]}
        step_d = min(0.45, math.hypot(dx, dy))
        return {"action": "forward", "dist": round(step_d, 3),
                "why": (f"瑙勫垝锛氭部 A* 璺緞锛坽len(best_path)} 鏍硷級鍓嶅線杈圭晫{tk}锛?
                        f"鍓嶈 {math.hypot(dx, dy):.2f}m锛屽墠杩?{step_d:.2f}m"),
                "sector": 0, "clearance": None,
                "target": [round(wx, 2), round(wy, 2)]}

    def run(self, goal, max_steps, mode="patrol"):
        self.running = True
        self.stop_flag = False
        self.state = "running"
        self.step = 0
        self.goal = goal
        self.mode = mode
        self.door = None
        self.trace = []
        self.turn_streak = 0
        self.visited = set()
        self.scan_accum = 0.0
        self.forced_escape = False
        self.cell = None
        label = "鎵鹃棬" if mode == "door" else "宸￠€?
        self.add("system", content=f"寮€濮媨label}锛歿goal}锛堟渶澶?{max_steps} 姝ワ紝鐪嬪浘鍐崇瓥={'寮€' if self.vision else '鍏?}锛?)
        history = []
        try:
            st0 = state_get()
            self.start_pose = dict(st0.get("pose") or {})
            self.add("system", content=f"璧风偣浣嶅Э {self.start_pose}")
            while self.step < max_steps and not self.stop_flag:
                try:
                    st = state_get()
                except Exception as e:
                    self.add("system", content=f"鍙栫姸鎬佸け璐ワ紙{type(e).__name__}锛夛紝2 绉掑悗閲嶈瘯鏈")
                    time.sleep(2.0)
                    continue
                cl = sector_clearance(st.get("lidar") or [])
                with self.lock:
                    self.sectors = cl
                pose = st.get("pose") or {}
                with self.lock:
                    self.trace.append({"x": round(pose.get("x", 0), 3),
                                       "y": round(pose.get("y", 0), 3),
                                       "yaw": round(pose.get("yaw", 0), 3),
                                       "t": round(time.time(), 1)})
                    if len(self.trace) > 600:
                        self.trace = self.trace[-600:]
                mx = self._map_update(st)  # 寤哄浘锛氫綅濮?闆疯揪 鈫?鏍呮牸 鈫?PNG/JSON/NPZ
                ascii_rows, ascii_meta = self.map.ascii_grid(
                    pose, radius_m=9.0, step=0.6, frontiers=mx.get("frontiers"))
                explored_pct = 0.0
                try:
                    known = mx["known_cells"]
                    occ = mx["occ_cells"]
                    if known:
                        explored_pct = round(100.0 * (known - occ) / known, 1)
                except Exception:
                    pass
                plan_sug = []
                try:
                    self._plan_step(pose)
                    plan_sug = [[round(p[0], 2), round(p[1], 2)]
                                for p in (self.plan_path[::4][:6] or [])]
                except Exception:
                    plan_sug = []
                obs = {
                    "pose": {"x": round(pose.get("x", 0), 2),
                             "y": round(pose.get("y", 0), 2),
                             "yaw": round(pose.get("yaw", 0), 2)},
                    "clearance_8sectors_m": {SECTORS[i]: (None if c is None else round(c, 2))
                                             for i, c in enumerate(cl)},
                    "map": {"known_cells": mx["known_cells"], "occ_cells": mx["occ_cells"],
                            "free_cells": mx["free_cells"], "visited_cells": mx["visited_cells"],
                            "explore_frontiers": mx["frontiers"][:4]},
                    "env": {
                        "ascii": ascii_rows,
                        "legend": "@=鑷繁 .=鍙蛋 #=闅滅 ?=鏈帰绱?*=鏈帰绱㈣竟鐣岋紱鍖楀湪涓婏紝瑗垮湪宸?,
                        "span_m": ascii_meta["span_m"], "step_m": ascii_meta["step_m"],
                        "explored_pct": explored_pct,
                        "frontiers": [[round(f.get("x", 0), 2), round(f.get("y", 0), 2),
                                       round(math.hypot(f.get("x", 0) - pose.get("x", 0),
                                                        f.get("y", 0) - pose.get("y", 0)), 2)]
                                      for f in (mx.get("frontiers") or [])[:8]],
                        "recent_actions": self.acts[-5:],
                        "plan_suggestion": plan_sug,
                    },
                    "step": self.step,
                    "goal": goal,
                }
                force = None
                img = None
                map_b64 = None
                if self.vision and not force:
                    try:
                        img = base64.b64encode(http_get_bytes("/api/left.jpg")).decode()
                    except Exception as e:
                        self.add("system", content=f"鍙栧浘澶辫触 {type(e).__name__}: {e}")
                try:
                    map_b64 = base64.b64encode(self.map.to_png_focus(
                        pose, plan=self.plan_path,
                        frontier=[(f.get("x", 0), f.get("y", 0), f.get("size", 0))
                                  for f in (mx.get("frontiers") or [])])).decode()
                except Exception as e:
                    self.add("system", content=f"鍦板浘娓叉煋澶辫触 {type(e).__name__}: {e}")
                # 鏍呮牸璁块棶璁板綍锛?.5m 涓€鏍硷紝鐢ㄦ潵鍒ゆ柇"杩欎釜鏂瑰悜鍘昏繃娌℃湁"锛?                cell = (round(pose.get("x", 0) / 0.5), round(pose.get("y", 0) / 0.5))
                with self.lock:
                    self.visited.add(cell)
                    self.cell = cell
                # 浠诲姟瑙勫垯锛氬師鍦版壂瑙嗘弧涓€鍦堣繕娌＄湅鍒伴棬 鈫?蹇呴』绂诲紑鏈尯鍩熷幓鍒鎵?                if self.mode == "door" and self.scan_accum >= 5.5 and not self.forced_escape:
                    force = self._explore(pose, cl)
                    if force:
                        self.forced_escape = True
                        self.add("explorer", content=(
                            f"鍘熷湴鎵 {math.degrees(self.scan_accum):.0f}掳 鏈闂?鈫?"
                            f"鍚憑SECTORS[force['sector']]}锛堝噣绌?{force['clearance']:.2f}m锛?
                            f"璧板嚭鍘?{force['dist']}m 鎹㈠尯鍩?))
                    else:
                        self.add("explorer", content=(
                            f"鎵 {math.degrees(self.scan_accum):.0f}掳 鏈闂紝"
                            f"浣嗗叓鏂瑰噣绌洪兘 <0.45m锛屾棤璺彲閫€锛屽師鍦扮瓑寰?))
                        self.scan_accum = 0.0
                act = force
                if not act:
                    if NO_LLM:
                        act = {"action": "forward", "why": "娴嬭瘯妯″紡锛圖OG_NO_LLM=1锛夛細璺宠繃 GPT锛屼氦缁欒鍒掑櫒"}
                    else:
                        try:
                            act, raw = llm_decide(obs, history, img, self.mode, map_b64)
                            self.add("llm", content=act.get("why", ""), action=act.get("action"),
                                     args={k: v for k, v in act.items()
                                           if k in ("dist", "angle", "done")})
                            if isinstance(act.get("door"), dict):
                                with self.lock:
                                    self.door = act["door"]
                                d = act["door"]
                                self.add("door", content=(
                                    f"鐪嬭{d.get('kind') or '闂?}锛氭柟浣?{d.get('bearing_deg')}掳锛?
                                    f"璺濈绾?{d.get('dist_m')}m銆倇d.get('note') or ''}"
                                    if d.get("seen") else "鐢婚潰閲屾病鐪嬪埌闂紝缁х画鎵"))
                        except Exception as e:
                            self.add("system", content=f"LLM 澶辫触 {type(e).__name__}: {e}")
                            break
                if act.get("done") or act.get("action") == "stop":
                    self.add("system", content="LLM 鍒ゆ柇宸￠€诲畬鎴愶紝鍋滄")
                    break

                # 娌＄湅瑙侀棬鏃讹紝鍔ㄤ綔鐢?鍥句笂瑙勫垝"涓诲锛圙PT 浠嶆嫢鏈?stop / 鎶ラ棬 / 鍚﹀喅鏉冿級锛?                # 鐪嬭闂ㄥ悗浜ゅ洖 GPT 鍋氭帴杩戙€?                if self.planner and not (self.door or {}).get("seen"):
                    pa = self._plan_step(pose)
                    if pa:
                        self.add("planner", content=pa["why"], action=pa["action"],
                                 args={"angle": pa.get("angle"), "dist": pa.get("dist")},
                                 target=pa.get("target"))
                        act = pa

                a = act.get("action", "forward")
                with self.lock:
                    self.acts.append(a)
                    if len(self.acts) > 40:
                        self.acts = self.acts[-40:]
                if a in ("forward", "left", "right", "back"):
                    ok, reason, c = safety_check(st, a)
                    self.last_safety = reason
                    if not ok:
                        self.add("safety", content=f"鍚﹀喅 {a}锛歿reason}", veto=True)
                        clv = [c if c is not None else -1 for c in cl]
                        best = int(np.argmax(clv))
                        if best in (1, 2, 3):
                            turn = turn_goal(+MAX_TURN)
                            self.add("exec", tool="turn_left", note="杞悜绌烘椃渚?)
                        elif best in (5, 6, 7):
                            turn = turn_goal(-MAX_TURN)
                            self.add("exec", tool="turn_right", note="杞悜绌烘椃渚?)
                        else:
                            turn = None
                        if turn:
                            http_post("/api/action", {"goal": turn})
                            time.sleep(2.0)
                        self.step += 1
                        history.append({"role": "assistant",
                                        "content": json.dumps(act, ensure_ascii=False)})
                        history.append({"role": "user",
                                        "content": f"琚畨鍏ㄧ洃鐫ｅ櫒鍚﹀喅锛歿reason}銆傝鎹㈡柟鍚戙€?})
                        continue
                    want = float(act.get("dist", 0.4))
                    if c is not None and c < SAFE_DIST:
                        want = min(want, max(0.12, c - 0.25))
                    goal_json = move_goal(a, want)
                    self.add("safety", content=reason, veto=False)
                    tool = f"move_{a}"
                elif a in ("turn_left", "turn_right"):
                    ang = abs(float(act.get("angle", 0.4)))
                    goal_json = turn_goal(+ang if a == "turn_left" else -ang)
                    tool = a
                    self.add("safety", content="鍘熷湴杞悜涓嶆敼鍙樺噣绌猴紝鍏佽", veto=False)
                else:
                    self.add("system", content=f"鏈煡鍔ㄤ綔 {a}锛岃烦杩?)
                    self.step += 1
                    continue

                try:
                    p1 = (http_get("/api/brief").get("pose") or {})
                    t0 = time.time()
                    r = http_post("/api/action", {"goal": goal_json}, timeout=15)
                    p2 = (http_get("/api/brief").get("pose") or {})
                    moved = (((p2.get("x", 0) - p1.get("x", 0)) ** 2
                              + (p2.get("y", 0) - p1.get("y", 0)) ** 2) ** 0.5)
                    self.add("result", tool=tool, ok=bool(r.get("ok")),
                             status=r.get("status"),
                             moved=round(moved, 3), secs=round(time.time() - t0, 1),
                             detail=(r.get("wait") or r.get("send") or "")[-240:])
                except Exception as e:
                    self.add("result", tool=tool, ok=False,
                             detail=f"{type(e).__name__}: {e}")
                if tool in ("turn_left", "turn_right"):
                    self.turn_streak += 1
                    self.scan_accum += abs(min(MAX_TURN, float(act.get("angle", 0.4))))
                else:
                    self.turn_streak = 0
                    self.scan_accum = 0.0
                    self.forced_escape = False

                st2 = http_get("/api/brief")
                emg, why = emergency_check(st2, tool)
                if emg:
                    self.add("safety", content=f"绱ф€ュ仠姝細{why}", veto=True)
                    http_post("/api/stop", {})
                    break
                p2 = st2.get("pose") or {}
                self.add("step", n=self.step, pose={"x": round(p2.get("x", 0), 3),
                                                    "y": round(p2.get("y", 0), 3),
                                                    "yaw": round(p2.get("yaw", 0), 3)})
                self.step += 1
                history.append({"role": "assistant",
                                "content": json.dumps(act, ensure_ascii=False)})
                history.append({"role": "user", "content": "鍔ㄤ綔宸叉墽琛岋紝缁х画宸￠€汇€?})
                time.sleep(0.4)
        finally:
            try:
                http_post("/api/stop", {})
            except Exception:
                pass
            try:
                st3 = http_get("/api/brief")
                self.end_pose = dict(st3.get("pose") or {})
            except Exception:
                self.end_pose = {}
            d = self._displacement()
            self.running = False
            self.state = "done" if not self.stop_flag else "stopped"
            self.add("system", content=f"宸￠€荤粨鏉燂紝鍏?{self.step} 姝ワ紝浣嶇Щ {d}")


    def _displacement(self):
        end = self.end_pose
        if not end and self.trace:
            end = self.trace[-1]
        if not self.start_pose or not end:
            return "?"
        dx = end.get("x", 0) - self.start_pose.get("x", 0)
        dy = end.get("y", 0) - self.start_pose.get("y", 0)
        return f"{math.hypot(dx, dy):.2f}m (dx={dx:+.2f}, dy={dy:+.2f})"


PT = Patrol()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ct):
        self.send_response(code)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        here = os.path.dirname(os.path.abspath(__file__))
        if self.path in ("/", "/index.html", "/dashboard"):
            with open(os.path.join(here, "mission_dashboard.html"), "rb") as fh:
                self._send(200, fh.read(), "text/html; charset=utf-8")
            return
        if self.path.startswith("/patrol"):
            with open(os.path.join(here, "patrol_panel.html"), "rb") as fh:
                self._send(200, fh.read(), "text/html; charset=utf-8")
            return
        if self.path.startswith("/api/map"):
            # 鏈湴鑷缓鏍呮牸鍥撅紙涓嶄緷璧栫嫍鐨?SLAM 鏈嶅姟锛夛細/api/map 鍑?PNG锛?api/mapmeta 鍑烘憳瑕?            if self.path.startswith("/api/mapmeta"):
                mm = dict(PT.map_meta or {})
                mm["plan_path"] = list(PT.plan_path)
                mm["plan_target"] = PT.plan_target
                mm["map_dir"] = PT.map_dir
                self._send(200, json.dumps(mm, ensure_ascii=False).encode(),
                           "application/json; charset=utf-8")
                return
            try:
                png = PT.map.to_png()
                self._send(200, png, "image/png")
            except Exception as e:
                self._send(500, str(e).encode(), "text/plain")
            return
        if self.path.startswith("/api/patrol"):
            with PT.lock:
                s = {"state": PT.state, "step": PT.step, "goal": PT.goal,
                     "running": PT.running, "sectors": PT.sectors,
                     "mode": PT.mode, "door": PT.door, "trace": list(PT.trace),
                     "last_safety": PT.last_safety, "log": list(PT.log),
                     "start_pose": PT.start_pose, "end_pose": PT.end_pose,
                     "scan_accum": round(PT.scan_accum, 2),
                     "visited_cells": len(PT.visited),
                     "map": PT.map_meta,
                     "plan_path": list(PT.plan_path),
                     "plan_target": PT.plan_target,
                     "llm_secs": list(LLM_TIMINGS[-8:]),
                     "displacement": PT._displacement()}
            self._send(200, json.dumps(s, ensure_ascii=False).encode(),
                       "application/json; charset=utf-8")
            return
        for p in ("/api/state", "/api/left.jpg", "/api/right.jpg",
                  "/api/map", "/api/mapmeta"):
            if self.path.startswith(p):
                try:
                    r = OPENER.open(DOG + p, timeout=15)
                    ct = r.headers.get("Content-Type", "application/octet-stream")
                    data = r.read()
                    if p == "/api/state":
                        try:
                            j = json.loads(data.decode("utf-8"))
                            j.pop("left", None)
                            j.pop("right", None)
                            data = json.dumps(j, ensure_ascii=False).encode()
                        except Exception:
                            pass
                    self._send(200, data, ct)
                except Exception as e:
                    self._send(502, str(e).encode(), "text/plain")
                return
        self._send(404, b"not found", "text/plain")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n).decode() or "{}")
        if self.path.startswith("/api/patrol/start"):
            if PT.running:
                self._send(409, b'{"error":"running"}', "application/json")
                return
            goal = body.get("goal", "鑷富宸￠€伙紝瑕嗙洊鏇村鍖哄煙")
            steps = min(MAX_STEPS, int(body.get("max_steps", 20)))
            PT.vision = bool(body.get("vision", True))
            mode = body.get("mode", "patrol")
            if mode == "door" and "goal" not in body:
                goal = "鎵惧埌杩欓棿灞嬪瓙鍙互鍑哄幓鐨勯棬锛屽苟璧板埌闂ㄥ墠绾?.6绫冲"
            threading.Thread(target=PT.run, args=(goal, steps, mode),
                             daemon=True).start()
            self._send(200, b'{"ok":true}', "application/json")
            return
        if self.path.startswith("/api/patrol/stop"):
            PT.stop_flag = True
            try:
                http_post("/api/stop", {})
            except Exception:
                pass
            self._send(200, b'{"ok":true}', "application/json")
            return
        if self.path.startswith("/api/stop"):
            try:
                r = http_post("/api/stop", {})
                self._send(200, json.dumps(r).encode(), "application/json")
            except Exception as e:
                self._send(500, str(e).encode(), "text/plain")
            return
        if self.path.startswith(("/api/wake", "/api/action", "/api/run_mode",
                                 "/api/emotion", "/api/speak")):
            try:
                r = http_post(self.path.split("?")[0], body, timeout=25)
                self._send(200, json.dumps(r, ensure_ascii=False).encode(),
                           "application/json; charset=utf-8")
            except Exception as e:
                self._send(502, str(e).encode(), "text/plain")
            return
        self._send(404, b"not found", "text/plain")


def main():
    global DOG
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--dog", default=DOG)
    args = ap.parse_args()
    DOG = args.dog
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), H)
    print(f"[patrol] http://127.0.0.1:{args.port}/  鐙?{DOG}  LLM={LLM_MODEL}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
