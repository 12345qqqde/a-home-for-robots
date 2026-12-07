# -*- coding: utf-8 -*-
"""重新下载 X5 的唤醒词模型 (sherpa-onnx KWS, int8), 并生成"小蝎小蝎"的关键词文件.

仓库里已经带了 kws_model/ (6 MB), 一般不需要跑这个脚本.
只有在想换模型或文件损坏时才用:

    py tools/fetch_kws_model.py
"""
from pathlib import Path

import requests

ORG, REPO = 'pkufool', 'sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01'
OUT = Path(__file__).resolve().parent.parent / 'x5' / 'kws_model'
OUT.mkdir(parents=True, exist_ok=True)
API = 'https://www.modelscope.cn/api/v1/models/%s/%s' % (ORG, REPO)

# 模型分三个 onnx (encoder/decoder/joiner) + 词表; 测试音频不需要
WANT = ['.int8.onnx', 'tokens.txt']

# 关键词 = 音素序列 @ 标签. 三个声调变体都放进去, 提高命中率.
# 想换成别的唤醒词, 照着 tokens.txt 里的音素拼即可.
KEYWORDS = """x iǎo x iē x iǎo x iē @xiao_xie_xie1
x iǎo x iè x iǎo x iè @xiao_xie_xie4
x iǎo x ié x iǎo x ié @xiao_xie_xie2
"""


def main():
    r = requests.get(API + '/repo/files', timeout=20)
    r.raise_for_status()
    files = r.json()['Data']['Files']
    todo = [f for f in files
            if f.get('Type') != 'tree' and any(f['Name'].endswith(w) for w in WANT)]
    if not todo:
        raise SystemExit('仓库里没有找到预期文件, 可能模型已改名: %s/%s' % (ORG, REPO))
    for f in todo:
        name = f['Name']
        dst = OUT / name
        if dst.exists() and dst.stat().st_size > 1000:
            print('跳过 %-58s (已存在)' % name)
            continue
        resp = requests.get(API + '/repo?FilePath=' + name, timeout=300)
        if resp.status_code != 200 or len(resp.content) < 1000:
            print('失败 %-58s HTTP %d' % (name, resp.status_code))
            continue
        dst.write_bytes(resp.content)
        print('下载 %-58s %.2f MB' % (name, len(resp.content) / 1e6))

    (OUT / 'keywords_xiaoxie.txt').write_text(KEYWORDS, encoding='utf-8')
    print('\n关键词已写入', OUT / 'keywords_xiaoxie.txt')
    print('目录内容:', sorted(p.name for p in OUT.iterdir()))


if __name__ == '__main__':
    main()
