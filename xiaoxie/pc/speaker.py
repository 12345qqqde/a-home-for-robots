#!/usr/bin/env python3
"""声纹登记与识别 (跑在电脑上).

用 3D-Speaker 的 eres2net 提取 512 维说话人向量, 存进 speakers.json.
对话里每句话都会先比一遍: 超过门限就认成已登记的某个人, 否则算陌生人.

用法:
  py -3.10 speaker.py who a.wav          # 看这段录音最像谁
  py -3.10 speaker.py enroll 主人 a.wav b.wav   # 用几段录音登记一个人
  py -3.10 speaker.py list
  py -3.10 speaker.py forget 主人
"""
import json
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
MODEL = HERE / 'sv_model' / 'eres2net.onnx'
if not MODEL.exists():                       # 模型也可能放在仓库根目录
    _alt = HERE.parent / 'sv_model' / 'eres2net.onnx'
    if _alt.exists():
        MODEL = _alt
DB = HERE / 'speakers.json'
THRESHOLD = 0.38          # 余弦相似度门限; 同一个人的不同录音一般 0.5 以上


class Speaker:
    def __init__(self, model=MODEL, db=DB, threshold=THRESHOLD):
        import sherpa_onnx
        cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(model), num_threads=2, debug=False, provider='cpu')
        self.ex = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
        self.db, self.threshold = Path(db), float(threshold)
        self.people = json.loads(self.db.read_text(encoding='utf-8')) if self.db.exists() else {}

    # ---- 向量
    def embed(self, wav_bytes_or_path):
        import io
        if isinstance(wav_bytes_or_path, np.ndarray):      # 直接给波形 (16 kHz float)
            a = np.asarray(wav_bytes_or_path, np.float32)
            return self._embed_array(a)
        if isinstance(wav_bytes_or_path, (bytes, bytearray)):
            w = wave.open(io.BytesIO(wav_bytes_or_path))
        else:
            w = wave.open(str(wav_bytes_or_path))
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        if w.getframerate() != 16000:
            idx = (np.arange(int(len(a) * 16000 / w.getframerate())) * w.getframerate() / 16000).astype(int)
            a = a[np.clip(idx, 0, len(a) - 1)]
        return self._embed_array(a)

    def _embed_array(self, a):
        s = self.ex.create_stream()
        s.accept_waveform(16000, np.asarray(a, np.float32))
        s.input_finished()
        v = np.array(self.ex.compute(s), np.float32)
        n = float(np.linalg.norm(v)) + 1e-9
        return v / n

    def _reload_if_changed(self):
        """别的地方 (enroll_voice.py / 命令行) 改了库, 这个进程也要看到."""
        try:
            m = self.db.stat().st_mtime
        except OSError:
            return
        if m != getattr(self, '_mtime', None):
            self._mtime = m
            self.people = json.loads(self.db.read_text(encoding='utf-8'))

    # ---- 识别
    def identify(self, wav):
        """返回 (名字 or None, 相似度, 最接近的人)."""
        self._reload_if_changed()
        try:
            v = self.embed(wav)
        except Exception:
            return None, 0.0, None
        best, best_score = None, -1.0
        for name, vecs in self.people.items():
            # 每条登记向量各比一次取最高: 比"平均向量"更抗环境/距离差异
            sc = max(float(v @ np.asarray(x, np.float32)) for x in vecs)
            if sc > best_score:
                best, best_score = name, sc
        if best is not None and best_score >= self.threshold:
            return best, best_score, best
        return None, max(best_score, 0.0), best

    # ---- 登记
    def enroll(self, name, wavs, keep=5):
        vecs = list(self.people.get(name, []))
        for w in wavs:
            vecs.append(self.embed(w).tolist())
        self.people[name] = vecs[-keep:]        # 每人最多留 5 段, 太旧的不占地方
        self.db.write_text(json.dumps(self.people, ensure_ascii=False), encoding='utf-8')
        return len(self.people[name])

    def forget(self, name):
        ok = self.people.pop(name, None) is not None
        self.db.write_text(json.dumps(self.people, ensure_ascii=False), encoding='utf-8')
        return ok


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cmd, s = sys.argv[1], Speaker()
    if cmd == 'who':
        name, sc, near = s.identify(sys.argv[2])
        print('%s  相似度 %.2f  最接近 %s' % (name or '陌生人', sc, near))
    elif cmd == 'enroll':
        print('登记 %s: 用了 %d 段' % (sys.argv[2], s.enroll(sys.argv[2], sys.argv[3:])))
    elif cmd == 'list':
        print({k: len(v) for k, v in s.people.items()} or '(空)')
    elif cmd == 'forget':
        print('已删除' if s.forget(sys.argv[2]) else '没有这个人')
    else:
        print(__doc__)
