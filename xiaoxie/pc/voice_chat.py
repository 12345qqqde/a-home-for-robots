#!/usr/bin/env python3
"""小蝎的对话中枢 (跑在电脑上).

链路: X5 听到"小蝎小蝎"并录下后面的话 -> 发到这里 -> 本地转文字
      -> 调地瓜 AI 接口 (deepseek-v4-flash) 生成回答 -> 把回答发给 X5 说出来.

用法:
  py -3.10 voice_chat.py                 # 监听 0.0.0.0:9300, 回答发到 127.0.0.1:9100
  py -3.10 voice_chat.py --test x.wav    # 不上网络, 直接把一个 wav 走完整流程试一遍
协议 (接收录音): 8 字节 JSON 头长度 + JSON 头 + 8 字节 wav 长度 + wav (与 listener.py 对应)
"""
import argparse
import json
import socket
import struct
import threading
import time
import wave
from pathlib import Path

import numpy as np
import requests

from speaker import Speaker

HERE = Path(__file__).resolve().parent
# 模型 / 配置可以放在脚本同目录, 也可以放在仓库根目录 (tools/fetch_models.py 默认后者)
ROOT = HERE if (HERE / 'asr_model').exists() else HERE.parent
ASR_DIR = ROOT / 'asr_model'
CONF = HERE / 'voice_config.json' if (HERE / 'voice_config.json').exists() else ROOT / 'voice_config.json'

def system_prompt(n_servo=None, online=None, missing=None):
    """按"设计几个"和"现在在线几个"生成人设.

    n_servo: 身体设计上有几个舵机 (X5 的 expect). None 表示问不到服务.
    online:  现在真正应答的有几个. None 表示按 n_servo 算 (写死模式).
    missing: 期望有但没应答的 ID 列表, 只用来措辞.

    串在同一条总线上, 所以它们收到的目标位置一样, 总是同步动.
    关键: 设计 6 个但一个没接时, 不能说"我身上有 6 个舵机"——否则它会答应点头,
    然后动作失败, 用户听到"我点点头"却没有反应.
    """
    if n_servo is None:
        body = ('你现在连不上身体的控制服务，只能用表情和声音回应，'
                '不要答应做点头、摆动这类动作，也别主动提动作。')
        act = ''
    elif n_servo <= 0:
        body = ('你的身体现在没接上舵机，只能用表情和声音回应，'
                '不要答应做点头、摆动这类动作，也别主动提动作。')
        act = ''
    else:
        n_on = n_servo if online is None else online
        if n_on <= 0:
            body = ('你的身体设计上串了 %d 个舵机，但现在还没接上，'
                    '只能用表情和声音回应，不要答应做点头、摆动这类动作。'
                    % n_servo)
            act = '对方问你能不能动的时候，就说身体还没装好。'
        elif n_on < n_servo:
            body = ('你的身体设计上串了 %d 个舵机，现在只认到 %d 个%s，'
                    '动起来可能不完整。可以用 body_sweep 点头或摆动身体、'
                    'body_center 回正、body_release 松力让人手动摆你。'
                    % (n_servo, n_on,
                       '（缺 ID %s）' % list(missing) if missing else ''))
            act = '该做动作的时候直接调用工具，动作和说话一起发生，不要问对方要不要。'
        elif n_on == 1:
            body = ('你连着一个舵机，可以用 body_sweep 点头或摆动身体、'
                    'body_center 回正、body_release 松力让人手动摆你。')
            act = '该做动作的时候直接调用工具，动作和说话一起发生，不要问对方要不要。'
        else:
            body = ('你身上串了 %d 个舵机（一条总线，它们同步转动，像一整个身体），'
                    '可以用 body_sweep 点头或摆动身体、body_center 回正、'
                    'body_release 松力让人手动摆你。' % n_on)
            act = '该做动作的时候直接调用工具，动作和说话一起发生，不要问对方要不要。'
    return (
        '你叫小蝎，是一只有电子皮肤、会动身体的桌面小机器人：摸你会开心，拍你会不高兴。'
        + body + act +
        '这是连续对话：对方说完不用再叫你的名字，你接着聊就行。'
        '对方是用嘴说话，你的回答会被念出来，所以：只说口语，1 到 2 句，尽量 40 字以内；'
        '不要用括号、表情、markdown、序号；不要解释自己是模型；回答要具体、有温度。'
    )

# 能调用的身体动作
TOOLS = [
    {'type': 'function', 'function': {
        'name': 'body_sweep',
        'description': '让身体左右摆动几下，可以当点头、打招呼、开心地晃',
        'parameters': {'type': 'object', 'properties': {
            'times': {'type': 'integer', 'description': '摆几个来回，1 到 3，默认 2'},
            'span': {'type': 'integer', 'description': '摆幅，50 很小，100 适中，180 最大，默认 100'}}}}},
    {'type': 'function', 'function': {
        'name': 'body_center',
        'description': '把身体转回中间位置'}},
    {'type': 'function', 'function': {
        'name': 'body_release',
        'description': '松开舵机，让人可以用手扳动身体；松力后它不会自己保持姿势',
        'parameters': {'type': 'object', 'properties': {
            'on': {'type': 'boolean', 'description': 'true 松力，false 重新上力，默认 true'}}}}},
    {'type': 'function', 'function': {
        'name': 'remember_speaker',
        'description': '把现在这个人的声音记下来（声纹登记），以后就认得出是谁在说话。'
                       '只在对方明确让你记住他的声音、或告诉你他叫什么的时候调用',
        'parameters': {'type': 'object', 'properties': {
            'name': {'type': 'string', 'description': '怎么称呼这个人，例如 主人、小明'}},
            'required': ['name']}}},
]


# ------------------------------------------------------------------ 配置
def load_config():
    cfg = {'api_base': 'https://ai-api-public.d-robotics.cc/v1',
           'api_key': '', 'model': 'deepseek-v4-flash',
           'x5_host': '127.0.0.1', 'x5_port': 9100,
           'body_host': '127.0.0.1', 'body_port': 9101,
           'servo_count': 0,
           'max_tokens': 300, 'history': 6}
    if CONF.exists():
        cfg.update(json.loads(CONF.read_text(encoding='utf-8')))
    return cfg


def body_info(cfg, timeout=3.0):
    """问 X5 的身体服务现在有几个舵机在线. 连不上返回 None.

    X5 那边 body_server 启动后会扫 0~20 号 ID 逐个 ping, 所以串联了几个它自己就知道,
    这里只是把这个数字问过来, 让模型的人设和真实硬件保持一致.
    """
    try:
        s = socket.create_connection((cfg['body_host'], int(cfg['body_port'])), timeout=timeout)
        try:
            f = s.makefile('rwb')
            f.write(b'{"cmd": "info"}\n')
            f.flush()
            return json.loads(f.readline().decode())
        finally:
            s.close()
    except Exception:
        return None


# ------------------------------------------------------------------ 识别
class Asr:
    def __init__(self):
        import sherpa_onnx
        t = time.time()
        self.rec = sherpa_onnx.OfflineRecognizer.from_paraformer(
            paraformer=str(ASR_DIR / 'model.int8.onnx'), tokens=str(ASR_DIR / 'tokens.txt'),
            num_threads=2, sample_rate=16000, feature_dim=80, decoding_method='greedy_search')
        self.load_s = time.time() - t

    def text(self, wav_bytes):
        import io
        with wave.open(io.BytesIO(wav_bytes)) as w:
            sr = w.getframerate()
            x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        if sr != 16000:                       # 理论上都是 16k, 保险起见
            idx = (np.arange(int(len(x) * 16000 / sr)) * sr / 16000).astype(int)
            x = x[np.clip(idx, 0, len(x) - 1)]
        s = self.rec.create_stream()
        s.accept_waveform(16000, x)
        self.rec.decode_stream(s)
        return s.result.text.strip()


# ------------------------------------------------------------------ 对话
class Chat:
    def __init__(self, cfg):
        self.cfg = cfg
        self.msgs = []
        self.lock = threading.Lock()
        self.n_servo = None        # 设计上有几个舵机; None = 还没问过或问不到
        self.n_online = None       # 现在真正应答几个
        self.missing = []          # 期望有但没应答的 ID
        self._servo_t = 0.0        # 上次问的时间
        try:
            self.servo_fixed = max(0, int(cfg.get('servo_count') or 0))
        except (TypeError, ValueError):
            self.servo_fixed = 0
        self.tools = []
        self.refresh_body(force=True)

    def refresh_body(self, force=False):
        """确定"设计几个/在线几个", 决定人设和可用工具.

        两种模式:
          servo_count > 0  按配置写死, 完全不连 X5 —— 没有板子也能调人设/演示
          servo_count = 0  问 X5 身体服务 (9101) 的 info, 每 20 秒重查一次,
                           中途接上或拔掉舵机下一轮对话就会跟上
        问了连不上就记 None: 工具跟着收起来, 免得模型调用一个不存在的身体.
        """
        if self.servo_fixed:
            if self.tools:
                return
            self.n_servo = self.n_online = self.servo_fixed
            self.missing = []
            self.tools = self.build_tools()
            log('身体: 按配置固定 %d 个舵机 (不探测 X5)' % self.n_servo)
            return
        now = time.time()
        if not force and now - self._servo_t < 20.0:
            return
        self._servo_t = now
        info = body_info(self.cfg)
        if info is None:
            n, on, miss = None, None, []
            note = '问不到 (9101 没起?)'
        else:
            # X5 知道"设计上几个"(expect) 和"实际应答几个"(count),
            # 人设按 expect 说, 但一个没接时不能自称有身体.
            expect = int(info.get('expect') or 0)
            on = int(info.get('count') or 0)
            miss = list(info.get('missing') or [])
            n = expect or on
            if not on:
                note = '设计 %d 个, 一个都没接上' % n if n else '没接舵机'
            elif miss:
                note = '设计 %d 个, 在线 %d 个 %s, 缺 ID %s' % (expect, on, info.get('online'), miss)
            else:
                note = '%d 个舵机在线' % on
        if (n, on) != (self.n_servo, self.n_online) or not self.tools:
            self.n_servo, self.n_online, self.missing = n, on, miss
            self.tools = self.build_tools()
            log('身体: %s' % note)

    def build_tools(self):
        """按当前硬件状态挑要暴露给模型的工具."""
        out = []
        for t in TOOLS:
            name = t['function']['name']
            # 声纹锁关着时, "记住声音"调用了也做不到, 别给
            if name == 'remember_speaker' and not self.cfg.get('only_owner'):
                continue
            # 现在一个舵机都没应答就不给身体动作
            if name.startswith('body_') and not self.n_online:
                continue
            out.append(t)
        return out

    def _post(self, msgs, tools=None, who=None, near=None, score=0.0):
        self.refresh_body()
        sys_msg = system_prompt(self.n_servo, self.n_online, self.missing)
        if who:
            sys_msg += ('（现在说话的是你认识的“%s”，声音已经登记过了，语气亲近些；'
                        '不要再问要不要记住他的声音。）') % who
        elif near:
            sys_msg += ('（现在说话的人你不认识，最接近的是“%s”但只有 %.2f 的相似度。'
                        '礼貌、别太快熟络；人家让你记住声音再登记。）' % (near, score))
        else:
            sys_msg += '（现在说话的人你还没登记过声音。）'
        body = {'model': self.cfg['model'], 'temperature': 0.8,
                'max_tokens': int(self.cfg['max_tokens']),
                # 关掉思维链: 开着会先想一两百个 token, 说话要等好几秒
                'reasoning_effort': self.cfg.get('reasoning_effort', 'none'),
                'messages': [{'role': 'system', 'content': sys_msg}] + msgs}
        if tools:
            body['tools'] = tools
        r = requests.post(self.cfg['api_base'].rstrip('/') + '/chat/completions',
                          json=body, timeout=45,
                          headers={'Authorization': 'Bearer ' + self.cfg['api_key']})
        r.raise_for_status()
        return r.json()

    def ask(self, text, who=None, near=None, score=0.0, ctx=None):
        with self.lock:
            self.msgs.append({'role': 'user', 'content': text})
            keep = max(2, int(self.cfg['history']))
            msgs = self.msgs[-keep:]
            actions, usage = [], {}
            for _ in range(3):                 # 允许 "先做个动作, 再说一句"
                d = self._post(msgs, self.tools, who, near, score)
                usage = d.get('usage', usage)
                m = d['choices'][0]['message']
                calls = m.get('tool_calls') or []
                if not calls:
                    ans = clean((m.get('content') or '').strip())
                    if not ans:                # 少数模型会把内容放进 reasoning
                        ans = clean((m.get('reasoning_content') or '').strip())
                    self.msgs.append({'role': 'assistant', 'content': ans})
                    self.msgs += [{'role': 'assistant', 'content': '(%s)' % a} for a in actions]
                    return ans, usage, actions
                msgs = msgs + [m]
                for c in calls:
                    fn = c['function']
                    try:
                        a = json.loads(fn.get('arguments') or '{}')
                    except ValueError:
                        a = {}
                    res = run_tool(fn['name'], a, self.cfg, ctx)
                    log('动作: %s %s -> %s' % (fn['name'], a, res))
                    actions.append('%s %s' % (fn['name'], '成功' if res.get('ok') else '失败'))
                    msgs = msgs + [{'role': 'tool', 'tool_call_id': c['id'],
                                    'content': json.dumps(res, ensure_ascii=False)}]
            return '这个我没接上，你再说一遍好不好？', usage, actions


def run_tool(name, args, cfg, ctx=None):
    """把模型要的动作发给 X5 的身体服务."""
    cmd = {'cmd': 'info'}
    if name == 'body_sweep':
        cmd = {'cmd': 'sweep', 'times': int(args.get('times', 2) or 2),
               'span': int(args.get('span', 100) or 100), 'speed': 700}
    elif name == 'body_center':
        cmd = {'cmd': 'center'}
    elif name == 'body_release':
        cmd = {'cmd': 'torque', 'on': not bool(args.get('on', True))}
    elif name == 'remember_speaker':
        sp, wav = (ctx or {}).get('speaker'), (ctx or {}).get('wav')
        if sp is None or not wav:
            return {'ok': False, 'error': '没有可用的这段录音'}
        who = (args.get('name') or '').strip()[:12]
        if not who:
            return {'ok': False, 'error': '没说要记成谁'}
        n = sp.enroll(who, [wav])
        return {'ok': True, 'name': who, 'samples': n}
    try:
        s = socket.create_connection((cfg['body_host'], int(cfg['body_port'])), timeout=8)
        try:
            f = s.makefile('rwb')
            f.write((json.dumps(cmd, ensure_ascii=False) + '\n').encode())
            f.flush()
            return json.loads(f.readline().decode())
        finally:
            s.close()
    except Exception as err:
        return {'ok': False, 'error': repr(err)[:120]}


def clean(s):
    """把模型可能加的括号注、表情、markdown 去掉, 只留能念出来的话."""
    for ch in '*#`':
        s = s.replace(ch, '')
    out, depth = [], 0
    for c in s:
        if c in '（(':
            depth += 1
            continue
        if c in '）)':
            depth = max(0, depth - 1)
            continue
        if depth == 0:
            out.append(c)
    s = ''.join(out)
    s = ' '.join(s.split())
    return s[:120]


# ------------------------------------------------------------------ 让 X5 说话
def say_on_x5(text, cfg):
    """把要说的文字发给 X5 的播报服务, 由它合成并从模块播出来."""
    # X5 要合成 + 播完才回执, 长句子可能十几秒, 超时给宽一点
    s = socket.create_connection((cfg['x5_host'], int(cfg['x5_port'])), timeout=40)
    try:
        s.sendall(text.encode('utf-8') + b'\n')
        s.shutdown(socket.SHUT_WR)
        try:
            reply = s.recv(200).decode('utf-8', 'replace').strip()
        except socket.timeout:
            reply = '(没等到回执, 可能已经在播)'
    finally:
        s.close()
    return reply


# ------------------------------------------------------------------ 收录音
def recv_exact(conn, n):
    buf = b''
    while len(buf) < n:
        b = conn.recv(min(65536, n - len(buf)))
        if not b:
            raise ConnectionError('peer closed early')
        buf += b
    return buf


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def handle(conn, addr, out, asr, chat, cfg, spk):
    t0 = time.time()
    try:
        hlen = struct.unpack('<Q', recv_exact(conn, 8))[0]
        head = json.loads(recv_exact(conn, hlen).decode('utf-8'))
        wlen = struct.unpack('<Q', recv_exact(conn, 8))[0]
        wav = recv_exact(conn, wlen)
        conn.sendall(b'OK')
    except ConnectionError:
        return                          # 只是来探活/半途断开的连接, 不必报错
    except Exception as err:
        log('接收失败: %r' % (err,))
        return
    finally:
        conn.close()
    name = out / ('%s_%s.wav' % (time.strftime('%Y%m%d_%H%M%S'), addr[0].replace('.', '-')))
    name.write_bytes(wav)
    log('收到 %s %.2f s -> %s' % (addr[0], head.get('duration', 0), name.name))

    text = asr.text(wav)
    log('识别: %s' % (text or '(空)'))
    if not text:
        return
    if spk is None:                    # 声纹锁已关: 谁说话都答
        who, score, near = None, 0.0, None
    else:
        who, score, near = spk.identify(wav)
        log('声音: %s (相似度 %.2f, 最接近 %s)' % (who or '陌生人', score, near))
    owner = cfg.get('owner')
    if spk is not None and cfg.get('only_owner') and owner and who != owner:
        # 只听主人的: 别人的话不送模型, 也不留对话记忆
        log('不是 %s 在说话 (相似度 %.2f), 不出声' % (owner, score))
        reply = (cfg.get('stranger_reply') or '').strip()
        if reply:                          # 默认留空, 别人说话就安静
            try:
                say_on_x5(reply, cfg)
            except Exception as err:
                log('拒绝语播放失败: %r' % (err,))
        return
    try:
        ans, usage, actions = chat.ask(text, who=who, near=near, score=score,
                                       ctx={'speaker': spk, 'wav': wav})
    except Exception as err:
        log('对话失败: %r' % (err,))
        return
    log('回答: %s   [%.1fs, %s tokens, 动作 %s]' % (
        ans, time.time() - t0, usage.get('total_tokens', '?'), actions or '无'))
    if not ans:
        return
    try:
        log('X5 回执: %s' % say_on_x5(ans, cfg))
    except Exception as err:
        log('发给 X5 失败: %r' % (err,))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=9300)
    ap.add_argument('--out', default='voice')
    ap.add_argument('--test', help='本地试用: 直接把一个 wav 走完整流程')
    ap.add_argument('--servos', type=int, help='手动指定舵机个数 (0 = 自动问 X5), 例如 --servos 6')
    a = ap.parse_args()
    cfg = load_config()
    if a.servos is not None:
        cfg['servo_count'] = a.servos
    out = Path(a.out)
    out.mkdir(exist_ok=True)
    asr = Asr()
    chat = Chat(cfg)
    spk = Speaker(threshold=float(cfg.get('speaker_threshold', 0.38))) if cfg.get('only_owner') else None
    log('识别模型 %.2f s 加载完成; 模型 %s; 声纹锁 %s' % (
        asr.load_s, cfg['model'], (list(spk.people) or '无档案') if spk else '关闭'))

    if a.test:
        wav = Path(a.test).read_bytes()
        text = asr.text(wav)
        log('识别: %s' % (text or '(空)'))
        if text:
            who, score, near = spk.identify(wav) if spk else (None, 0.0, None)
            log('声音: %s (相似度 %.2f)' % (who or '陌生人', score))
            ans, usage, actions = chat.ask(text, who=who, near=near, score=score,
                                           ctx={'speaker': spk, 'wav': wav})
            log('回答: %s   [%s tokens, 动作 %s]' % (ans, usage.get('total_tokens', '?'), actions or '无'))
            log('X5 回执: %s' % say_on_x5(ans, cfg))
        return

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(('0.0.0.0', a.port))
    s.listen(16)
    log('对话服务 %d 端口就绪, 录音存 %s, 回答发往 %s:%d' % (
        a.port, out.resolve(), cfg['x5_host'], cfg['x5_port']))
    while True:
        conn, addr = s.accept()
        threading.Thread(target=handle, args=(conn, addr, out, asr, chat, cfg, spk), daemon=True).start()


if __name__ == '__main__':
    main()
