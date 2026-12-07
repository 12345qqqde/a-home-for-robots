#!/usr/bin/env python3
"""让鸭子说一句话

用法：
  python3 say.py "你好，我是小鸭"
  python3 say.py "你好" --provider edge --voice zh-CN-YunxiNeural --volume 80
"""

import argparse
import sys

import duck_voice as dv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text")
    ap.add_argument("--provider", choices=["breeze", "doubao", "piper", "edge"], default=None)
    ap.add_argument("--voice", default=None)
    ap.add_argument("--volume", type=int, default=80)
    a = ap.parse_args()
    p, dur = dv.say(a.text, provider=a.provider, voice=a.voice, volume=a.volume)
    print("spoken via %s, %.2fs" % (p, dur))
    return 0


if __name__ == "__main__":
    sys.exit(main())