# -*- coding: utf-8 -*-
"""下载 PC 端需要的离线模型 (仓库里不带, 因为太大).

用法:
    py -3.10 tools/fetch_models.py --all
    py -3.10 tools/fetch_models.py --asr      # 只要语音转文字
    py -3.10 tools/fetch_models.py --tts      # 只要离线语音合成
    py -3.10 tools/fetch_models.py --sv       # 只要声纹 (可选功能)

默认下载到仓库根目录的 asr_model/ / tts_local/ / sv_model/;
pc/ 下的脚本会自动向上找. 模型来自 ModelScope (魔搭), 国内可直连, 不需要账号.
"""
import argparse
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (repo, 文件列表, 目标目录, 说明); 文件名可写成 (仓库里的名字, 存到本地的名字)
ASR = ('pengzhendong/sherpa-onnx-paraformer-zh-small',
       ['model.int8.onnx', 'tokens.txt'], 'asr_model',
       'Paraformer 中文语音识别, 约 79 MB')
TTS = ('jianbing181/tts-sherpa-onnx-vits-zh-ll',
       ['model.onnx', 'lexicon.txt', 'tokens.txt',
        'date.fst', 'number.fst', 'phone.fst', 'new_heteronym.fst'], 'tts_local',
       'VITS 中文语音合成, 约 117 MB, 含 5 个音色')
SV = ('zyaztec/sherpa-onnx-3dspeaker-eres2net-base-sv-zh-cn',
      [('3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx', 'eres2net.onnx')],
      'sv_model', 'eres2net 声纹, 约 40 MB, 可选 (声纹锁 / 登记用)')


def fetch(repo, names, outdir, desc):
    org, name = repo.split('/')
    api = 'https://www.modelscope.cn/api/v1/models/%s/%s/repo?FilePath=' % (org, name)
    out = ROOT / outdir
    out.mkdir(exist_ok=True)
    print('== %s -> %s/' % (desc, outdir))
    ok = True
    for item in names:
        src, dst_name = (item, item) if isinstance(item, str) else item
        dst = out / dst_name
        if dst.exists() and dst.stat().st_size > 1000:
            print('   跳过 %-22s (已存在 %.1f MB)' % (dst_name, dst.stat().st_size / 1e6))
            continue
        try:
            with urllib.request.urlopen(api + urllib.parse.quote(src), timeout=600) as r:
                data = r.read()
            if len(data) < 1000:
                raise RuntimeError('下载内容过小 (%d 字节)' % len(data))
            dst.write_bytes(data)
            print('   %-22s %.1f MB' % (dst_name, len(data) / 1e6))
        except Exception as err:
            print('   %-22s 失败: %s' % (dst_name, err))
            ok = False
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--asr', action='store_true')
    ap.add_argument('--tts', action='store_true')
    ap.add_argument('--sv', action='store_true')
    ap.add_argument('--all', action='store_true')
    a = ap.parse_args()
    if not (a.asr or a.tts or a.sv or a.all):
        a.all = True

    ok = True
    if a.all or a.asr:
        ok &= fetch(*ASR)
    if a.all or a.tts:
        ok &= fetch(*TTS)
    if a.sv:
        ok &= fetch(*SV)
    print('\n完成' if ok else '\n有文件下载失败, 重跑一次即可断点续传')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
