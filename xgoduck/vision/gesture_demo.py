#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""手势控制：用板载 yolo11n_pose 读人体关键点，识别举手/挥手/指向/张臂，映射成动作。

    python3 gesture_demo.py --duck 172.20.10.6 --start-camera            # 只看，不动
    python3 gesture_demo.py --duck 172.20.10.6 --start-camera --live     # 真发指令

只用手臂关键点，不需要手部模型，所以能认的是：
    举手 / 双手举  -> 停
    挥手          -> 向前一小步
    指向（伸手）   -> 朝那侧转
    双臂张开      -> 停
比心、剪刀手这类手指手势需要手部关键点模型，这里不做。

安全：和 vision_follow 同一套，限速 + 500 ms 看门狗 + 退出补零。
"""

from __future__ import annotations

import argparse
import collections
import os
import sys
import time

DEFAULT_HBM = "/opt/hobot/model/s100/basic/yolo11n_pose_nashe_640x640_nv12.hbm"
DEMO_ROOT = "/app/pydev_demo"

# COCO 17 关键点里用得到的几个
NOSE = 0
L_SHOULDER, R_SHOULDER = 5, 6
L_ELBOW, R_ELBOW = 7, 8
L_WRIST, R_WRIST = 9, 10
L_HIP, R_HIP = 11, 12
KP_CONF = 0.30


def _log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def _import_utils():
    if DEMO_ROOT not in sys.path:
        sys.path.append(DEMO_ROOT)
    import utils.preprocess_utils as pre
    import utils.postprocess_utils as post
    return pre, post


class BpuPose:
    """yolo11n_pose on BPU，返回 [{'box','conf','kpts'(17,2),'kscore'(17,)}]。"""

    def __init__(self, model_path=DEFAULT_HBM, conf=0.35, iou=0.45, bpu_cores=(0,)):
        import hbm_runtime
        import numpy as np

        if not os.path.isfile(model_path):
            raise SystemExit("pose 模型不存在: %s" % model_path)
        self.np = np
        self.pre, self.post = _import_utils()
        self.model = hbm_runtime.HB_HBMRuntime(model_path)
        name = self.model.model_names[0]
        self.model_name = name
        self.input_names = self.model.input_names[name]
        self.output_names = self.model.output_names[name]
        shapes = self.model.input_shapes[name]
        self.quants = self.model.output_quants[name]
        self.input_H = int(shapes[self.input_names[0]][1])
        self.input_W = int(shapes[self.input_names[0]][2])
        self.conf = float(conf)
        self.iou = float(iou)
        self.conf_raw = -np.log(1 / self.conf - 1)
        self.strides = [8, 16, 32]
        self.anchors = [80, 40, 20]
        self.weights = np.arange(16, dtype=np.float32)[np.newaxis, np.newaxis, :]
        self.infer_ms = 0.0
        try:
            self.model.set_scheduling_params(bpu_cores={name: list(bpu_cores)})
        except Exception:
            pass

    def __call__(self, frame):
        np = self.np
        h, w = frame.shape[:2]
        t0 = time.monotonic()
        img = self.pre.resized_image(frame, self.input_W, self.input_H, 1)
        y, uv = self.pre.bgr_to_nv12_planes(img)
        out = self.model.run({
            self.model_name: {self.input_names[0]: y, self.input_names[1]: uv}
        })[self.model_name]
        fp32 = self.post.dequantize_outputs(out, self.quants)

        boxes_all, scores_all, ids_all, kp_all, ks_all = [], [], [], [], []
        for i in range(3):
            ck = self.output_names[3 * i]
            bk = self.output_names[3 * i + 1]
            kk = self.output_names[3 * i + 2]
            scores, ids, valid = self.post.filter_classification(fp32[ck], self.conf_raw)
            if not len(valid):
                continue
            boxes_all.append(self.post.decode_boxes(
                fp32[bk], valid, self.anchors[i], self.strides[i], self.weights))
            kx, ks = self.post.decode_kpts(fp32[kk], valid, self.anchors[i], self.strides[i])
            kp_all.append(kx)
            ks_all.append(ks)
            scores_all.append(scores)
            ids_all.append(ids)
        if not boxes_all:
            self.infer_ms = (time.monotonic() - t0) * 1000.0
            return []
        boxes = np.concatenate(boxes_all, axis=0)
        scores = np.concatenate(scores_all, axis=0)
        ids = np.concatenate(ids_all, axis=0)
        kp = np.concatenate(kp_all, axis=0)
        ks = np.concatenate(ks_all, axis=0)
        keep = np.array(self.post.NMS(boxes, scores, ids, self.iou)).reshape(-1)
        if not len(keep):
            self.infer_ms = (time.monotonic() - t0) * 1000.0
            return []
        xyxy = self.post.scale_coords_back(boxes[keep], w, h,
                                           self.input_W, self.input_H, 1)
        kp_xy, kp_sc = self.post.scale_keypoints_to_original_image(
            kp[keep], ks[keep], [tuple(b) for b in boxes[keep]],
            w, h, self.input_W, self.input_H, 1)
        res = []
        for b, s, c, kxy, ksc in zip(xyxy, scores[keep], ids[keep], kp_xy, kp_sc):
            res.append({"box": tuple(float(v) for v in b), "conf": float(s),
                        "cls": int(c), "kpts": kxy, "kscore": ksc})
        self.infer_ms = (time.monotonic() - t0) * 1000.0
        return res


class GestureReader:
    """关键点 -> 手势。带一点时序，用来认挥手。"""

    HISTORY = 1.2   # 秒

    def __init__(self):
        self._wave = {"left": collections.deque(), "right": collections.deque()}

    def _hand_state(self, pose):
        k, sc = pose["kpts"], pose["kscore"]
        ok = sc > KP_CONF
        # 只要求双肩；髋经常不在画面里（人离得近时只拍到上半身）
        if not (ok[L_SHOULDER] and ok[R_SHOULDER]):
            return None
        sh_y = (k[L_SHOULDER][1] + k[R_SHOULDER][1]) / 2.0
        sh_w = abs(k[L_SHOULDER][0] - k[R_SHOULDER][0])
        if sh_w < 8:
            return None
        cx = (k[L_SHOULDER][0] + k[R_SHOULDER][0]) / 2.0
        hands = {}
        for side, idx in (("left", L_WRIST), ("right", R_WRIST)):
            if not ok[idx]:
                continue
            wx, wy = k[idx]
            hands[side] = {
                "x": wx, "y": wy,
                "above": wy < sh_y - 0.15 * sh_w,
                "far": abs(wx - cx) > 0.85 * sh_w,
                "level": abs(wy - sh_y) < 0.55 * sh_w,
            }
        return {"hands": hands, "sh_y": sh_y, "sh_w": sh_w, "cx": cx}

    def classify(self, pose):
        st = self._hand_state(pose)
        if st is None:
            return None
        hands = st["hands"]
        now = time.monotonic()

        # 挥手：手在肩以上，且 x 方向来回变
        for side, h in hands.items():
            dq = self._wave[side]
            if h["above"]:
                dq.append((now, h["x"]))
            else:
                dq.clear()
            while dq and now - dq[0][0] > self.HISTORY:
                dq.popleft()
            if len(dq) >= 5:
                xs = [p[1] for p in dq]
                dirs = [1 if b > a + 2 else (-1 if b < a - 2 else 0)
                        for a, b in zip(xs, xs[1:])]
                dirs = [d for d in dirs if d]
                flips = sum(1 for a, b in zip(dirs, dirs[1:]) if a != b)
                if flips >= 2:
                    return {"gesture": "挥手", "side": side, "conf": pose["conf"]}

        up = [s for s, h in hands.items() if h["above"]]
        far = [s for s, h in hands.items() if h["far"] and h["level"]]
        if len(up) >= 2:
            return {"gesture": "双手举", "side": "-", "conf": pose["conf"]}
        if len(up) == 1:
            return {"gesture": "举手", "side": up[0], "conf": pose["conf"]}
        if len(far) >= 2:
            return {"gesture": "双臂张开", "side": "-", "conf": pose["conf"]}
        if len(far) == 1:
            return {"gesture": "指向", "side": far[0], "conf": pose["conf"]}
        return None


def gesture_to_twist(g, max_vx=0.06, max_wz=0.35):
    """手势 -> (twist, 说明)。"""
    if g is None:
        return (0.0, 0.0, 0.0), "无手势"
    name, side = g["gesture"], g["side"]
    if name == "挥手":
        return (max_vx, 0.0, 0.0), "挥手 -> 向前"
    if name in ("举手", "双手举", "双臂张开"):
        return (0.0, 0.0, 0.0), "%s -> 停" % name
    if name == "指向":
        wz = max_wz if side == "left" else -max_wz
        return (0.0, 0.0, wz), "指向%s -> 转%s" % (
            "左" if side == "left" else "右", "左" if side == "left" else "右")
    return (0.0, 0.0, 0.0), name


def main(argv=None):
    ap = argparse.ArgumentParser(description="鸭子的手势识别")
    ap.add_argument("--duck", default=os.environ.get("DUCK_HOST", "172.20.10.6"))
    ap.add_argument("--port", type=int, default=9527)
    ap.add_argument("--stream-path", default="/api/media/camera/stream")
    ap.add_argument("--start-camera", action="store_true")
    ap.add_argument("--model", default=DEFAULT_HBM)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--set-policy", action="store_true")
    ap.add_argument("--seconds", type=float, default=0)
    ap.add_argument("--max-vx", type=float, default=0.06)
    ap.add_argument("--max-wz", type=float, default=0.35)
    ap.add_argument("--save-frame", default="")
    args = ap.parse_args(argv)

    import cv2
    import numpy as np

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import vision_follow as vf

    hdrs = {}
    if args.stream_path.startswith("/api/media/"):
        hdrs["X-Device-Test"] = "1"
    if args.start_camera:
        try:
            vf.start_media_camera(args.duck, args.port, hdrs)
            time.sleep(1.2)
        except Exception as exc:  # noqa: BLE001
            _log("启动相机失败:", exc)

    link = vf.DuckLink(args.duck, args.port)
    pose = BpuPose(args.model)
    src = vf.MjpegSource(args.duck, args.port, path=args.stream_path, headers=hdrs)
    src.start()
    _log("手势识别启动：", "LIVE" if args.live else "dry-run", "| 流", args.stream_path)

    if args.live:
        try:
            st = link.status()
            if st.get("mode") != "policy" and args.set_policy:
                link.set_mode("policy")
                _log("已切 policy")
        except Exception as exc:  # noqa: BLE001
            _log("连不上鸭子:", exc)
            return 4

    reader = GestureReader()
    t0 = time.time()
    last_log = 0.0
    try:
        while True:
            if args.seconds and time.time() - t0 > args.seconds:
                break
            jpeg, _ts = src.latest()
            if jpeg is None:
                time.sleep(0.05)
                continue
            frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
            if frame is None:
                continue
            poses = pose(frame)
            target = max(poses, key=lambda p: p["conf"]) if poses else None
            g = reader.classify(target) if target else None
            twist, note = gesture_to_twist(g, args.max_vx, args.max_wz)

            if args.live:
                try:
                    link.command(twist)
                except Exception as exc:  # noqa: BLE001
                    _log("下发失败:", exc)
                finally:
                    pass

            now = time.time()
            if now - last_log > 1.0:
                last_log = now
                _log("姿态 %d 人 | 手势 %s | 推理 %.0f ms"
                     % (len(poses), note if g else "无", pose.infer_ms))
            if args.save_frame and frame is not None and now - t0 > 2.0:
                img = frame.copy()
                for p in poses:
                    x1, y1, x2, y2 = [int(v) for v in p["box"]]
                    cv2.rectangle(img, (x1, y1), (x2, y2), (0, 255, 0), 1)
                    for i, (kx, ky) in enumerate(p["kpts"]):
                        if p["kscore"][i] > KP_CONF:
                            cv2.circle(img, (int(kx), int(ky)), 3, (0, 255, 255), -1)
                cv2.imwrite(args.save_frame, img)
                _log("已存标注帧:", args.save_frame)
                args.save_frame = ""
            time.sleep(0.02)
    except KeyboardInterrupt:
        _log("Ctrl-C")
    finally:
        if args.live:
            try:
                link.command((0.0, 0.0, 0.0))
            except Exception:
                pass
        src.stop()
        _log("退出")
    return 0


if __name__ == "__main__":
    sys.exit(main())
