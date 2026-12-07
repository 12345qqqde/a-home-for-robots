# -*- coding: utf-8 -*-
"""gesture_features.py - 手势特征抽取 (训练与推理共用同一份, 保证一致).

从电阻帧窗口 (20,32,32) 抽取:
  1) X_res: 归一化后的 20 帧窗口 (调用方已减基线/按人归一化)
  2) X_hand: 20 维手工物理特征 (内部按 norm 归一化)

训练时 build_csv_dataset.py 调用这里; 推理时 rdk_model_infer.py 调用这里。
任何改动必须两边同步, 否则模型失效。
"""
import numpy as np

RES_FRAMES = 20
HAND_DIM = 20


def make_window(frames, norm):
    """把任意长度电阻帧序列 -> (20,32,32) 固定窗口, 已按 norm 归一化.

    frames: (T,32,32) 已减基线的差分帧
    norm: 归一化尺度 (该人/该段的 p95 能量)
    """
    w = np.asarray(frames, dtype=np.float32)
    if len(w) == 0:
        return np.zeros((RES_FRAMES, 32, 32), np.float32)
    if len(w) < RES_FRAMES:
        w = np.repeat(w, int(np.ceil(RES_FRAMES / len(w))), axis=0)
    idx = np.linspace(0, len(w) - 1, RES_FRAMES).astype(int)
    w = w[idx]
    return w / max(norm, 1e-6)


def hand_feat(win):
    """从已归一化的 (20,32,32) 窗口抽 20 维手工特征."""
    win = np.asarray(win, dtype=np.float32)
    E = np.clip(win, 0, None).reshape(len(win), -1).sum(axis=1)
    dur = len(win) / 100.0
    peak = float(E.max())
    mean = float(E.mean())
    plateau = float((E > 0.6 * E.max()).mean())
    cents, areas, diams = [], [], []
    for f in win:
        a = np.clip(f, 0, None)
        if a.sum() < 1e-3:
            cents.append((16.0, 16.0)); areas.append(0.0); diams.append(0.0)
            continue
        m = a > 0.25 * a.max()
        ys, xs = np.nonzero(m)
        if len(ys) == 0:
            cents.append((16.0, 16.0)); areas.append(0.0); diams.append(0.0)
            continue
        wgt = a[ys, xs]
        cy = float((ys * wgt).sum() / wgt.sum())
        cx = float((xs * wgt).sum() / wgt.sum())
        cents.append((cy, cx))
        areas.append(len(ys) / 1024.0)
        diams.append(float(max(ys.max() - ys.min(), xs.max() - xs.min())) / 32.0)
    cents = np.array(cents)
    disp = np.linalg.norm(np.diff(cents, axis=0), axis=1) if len(cents) > 1 else np.array([0.0])
    net = float(np.linalg.norm(cents[-1] - cents[0]))
    path = float(disp.sum())
    maxd = max(diams) if diams else 0.0
    maxa = max(areas) if areas else 0.0
    feats = [peak, mean, plateau, net, path, net / (maxd + 1e-6),
             maxa, float(np.mean(areas)), maxd, dur,
             cents[0][0] / 32, cents[0][1] / 32,
             cents[-1][0] / 32, cents[-1][1] / 32,
             float(np.std(E)), float(np.percentile(E, 90)),
             float(np.percentile(E, 10)), float(path / (maxd + 1e-6)),
             dur, float(np.mean(np.abs(np.diff(E))))]
    return np.array(feats, dtype=np.float32)


def energy(frames):
    f = np.asarray(frames, dtype=np.float32)
    return np.clip(f, 0, None).reshape(len(f), -1).sum(axis=1)


def split_events(eng, idle_level, label):
    """能量包络切事件, 与 build_csv_dataset.py 完全一致."""
    n = len(eng)
    if n < 10:
        return []
    p95 = float(np.percentile(eng, 95))
    span = max(p95 - idle_level, 1.0)
    thr = idle_level + 0.25 * span
    rel = idle_level + 0.12 * span
    if label == "拍打":
        min_len, max_gap = 3, 8
    elif label == "按压":
        min_len, max_gap = 15, 25
    else:
        min_len, max_gap = 8, 15
    evs, i = [], 0
    while i < n:
        if eng[i] > thr:
            s = i; last = i; i += 1; gap = 0
            while i < n and gap < max_gap:
                if eng[i] > rel:
                    last = i; gap = 0
                else:
                    gap += 1
                i += 1
            if last - s + 1 >= min_len:
                evs.append((s, last))
        else:
            i += 1
    return evs
