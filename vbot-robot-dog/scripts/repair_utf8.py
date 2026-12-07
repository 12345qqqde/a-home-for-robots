# -*- coding: utf-8 -*-
"""repair_utf8.py —— 修复"UTF-8 被 cp936 解码时丢了第 3 字节"的文件。

特征：3 字节 UTF-8 字符的前两字节完好，第 3 字节被替换成 '?'(0x3f)。
本脚本按"已知前两字节 + 上下文"在 64 个候选字符里挑最可能的一个：
  1. 先查人工整理的标点/制表符优先表（EF BC/EF BF/E3 80/E2 80/E2 86/E2 94 等前缀）
  2. 再按中文常用字频表排序取最高频
用法：python repair_utf8.py <file> [--dry]
"""
import sys

# 前缀 → 该前缀下最可能的字符（按用途排优先级）
PRIOR = {
    b"\xef\xbc": "：，（）；？！、",     # 全角标点
    b"\xef\xbf": "？",
    b"\xe3\x80": "。（）、《》「」",
    b"\xe2\x80": "—–…''\"\"",
    b"\xe2\x86": "→←↑↓",
    b"\xe2\x94": "─├└│┌┐┘┤┬┴┼",
    b"\xe2\x9c": "✓",
    b"\xe2\x96": "■□▲△▼▽",
    b"\xe2\x98": "★☆",
    b"\xe2\x89": "≤≥≈",
    b"\xc2\xb7": "·",
    b"\xc3\x97": "×",
    b"\xe5\x8d": "单双",
    b"\xe4\xb8": "上中下三不个为与",
    b"\xe5\x89": "前",
    b"\xe5\x90": "后向",
    b"\xe5\xb7": "左已带",
    b"\xe5\x8f": "右发",
    b"\xe9\x9b": "雷达雾雪",
    b"\xe4\xbd": "位你他",
    b"\xe6\x9c": "机有本朝",
    b"\xe7\xa1": "确碰",
    b"\xe6\x9e": "械构",
    b"\xe7\x8b": "狗状独",
    b"\xe8\x84": "脑",
    b"\xe7\xac\x94": "笔",
}

# 中文常用字（高频在前）——用来在候选里挑最可能的
FREQ = (
    "的一是不了在人有我他这为之大来以个中上们到说国和地也子时道出而要于就下得可你年生"
    "自会那后能对着事其里所去行过家十用发天如然作方成者多日都三小军二无同么经法当起与好"
    "看学进种将还分此心前面又定见只主没公从知全现情明想或但位头回走美点月给色路关住件打"
    "把被让东南西北左右前后面里外中间上下高低多少快慢前后远近大小长短位置速度方向障碍"
    "机器狗雷达相机图像地图栅格占用记忆探索边界前沿路径规划决策大脑动作转向前进后退停止"
    "安全监督器硬规则否决姿态站立充电睡眠巡检巡逻找门屋子房间出口走廊开口玻璃门框距离"
    "角度弧度净空扇区像素坐标位移偏航姿态里程计建图定位跟踪帧率延迟超时重试日志面板监控"
    "实时视频激光视觉双目立体声唤醒语音插头电池电压电量线程进程内存CPU负载网络隧道端口"
    "服务请求响应字段枚举参数模板预设任务执行状态成功失败取消预算步长阈值上限下限"
)

FREQ_SET = {c: i for i, c in enumerate(FREQ)}


def candidates(b1, b2):
    out = []
    for b3 in range(0x80, 0xC0):
        try:
            out.append(bytes([b1, b2, b3]).decode("utf-8"))
        except Exception:
            pass
    return out


def pick(b1, b2, prev_char, next_char):
    pre = bytes([b1, b2])
    # 1) 人工优先表：命中且候选里存在 → 直接用
    hint = PRIOR.get(pre) or PRIOR.get(pre + b"\x00", "")
    cands = candidates(b1, b2)
    if not cands:
        return "?"
    if hint:
        for h in hint:
            if h in cands:
                return h
    # 2) 字频优先
    best, best_rank = cands[0], 10 ** 9
    for c in cands:
        r = FREQ_SET.get(c, 10 ** 6)
        if r < best_rank:
            best, best_rank = c, r
    return best


def repair(path, dry=False):
    raw = open(path, "rb").read()
    bom = raw[:3] == b"\xef\xbb\xbf"
    txt = raw.decode("utf-8-sig")
    b = txt.encode("mbcs", errors="replace")
    # 逐个解码，遇到坏字节就用候选替换
    chars = []
    i = 0
    n = len(b)
    hits = 0
    while i < n:
        c = b[i]
        if c < 0x80:
            chars.append(chr(c))
            i += 1
            continue
        ln = 2 if c < 0xE0 else (3 if c < 0xF0 else 4)
        seg = b[i:i + ln]
        try:
            ch = seg.decode("utf-8")
            chars.append(ch)
            i += ln
            continue
        except UnicodeDecodeError:
            pass
        if ln == 3:
            # 关键：丢字节时第 3 个位置上是"下一个字符"的首字节（如 \n）。
            # 只吃 2 字节，把第 3 字节留给下一轮，否则会把换行/后续字符吃掉。
            third = b[i + 2] if i + 2 < n else 0
            ch = pick(seg[0], seg[1], chars[-1] if chars else "", "")
            chars.append(ch)
            hits += 1
            i += 2 if not (0x80 <= third <= 0xBF) else 3
        elif ln == 2:
            ok = False
            for b2 in range(0x80, 0xC0):
                try:
                    ch = bytes([c, b2]).decode("utf-8")
                except Exception:
                    continue
                chars.append(ch)
                ok = True
                hits += 1
                break
            i += 2
            if not ok:
                chars.append("?")
        else:
            chars.append("?")
            i += ln
    good = "".join(chars)
    print(f"{path}: 修补 {hits} 处，{len(good.splitlines())} 行")
    if not dry:
        open(path, "wb").write((b"\xef\xbb\xbf" if bom else b"") + good.encode("utf-8"))
        print(f"{path}: 已写入")
    return good


if __name__ == "__main__":
    dry = "--dry" in sys.argv
    for p in [a for a in sys.argv[1:] if not a.startswith("--")]:
        repair(p, dry)
