import os, time
import numpy as np
import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

M = '/tmp/npm_mp'
FACE = M + '/face_detection__face_detection_short_range.tflite'
POSE = M + '/pose__pose_landmark_lite.tflite'
HAND = M + '/hands__hand_landmark_lite.tflite'

# 造一张测试图：纯色 + 简单人脸状图案，验证推理链路能跑
img = np.zeros((480, 640, 3), dtype=np.uint8)
img[:] = (120, 130, 140)
cv2.circle(img, (320, 200), 90, (200, 180, 160), -1)   # 脸
cv2.circle(img, (290, 180), 12, (40, 40, 40), -1)      # 眼
cv2.circle(img, (350, 180), 12, (40, 40, 40), -1)
cv2.ellipse(img, (320, 240), (30, 12), 0, 0, 180, (60, 60, 60), 3)  # 嘴
rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
mpi = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

print('=== 1. FaceDetector ===')
try:
    opts = vision.FaceDetectorOptions(
        base_options=mp_python.BaseOptions(model_asset_path=FACE),
        running_mode=vision.RunningMode.IMAGE)
    det = vision.FaceDetector.create_from_options(opts)
    t = time.time()
    res = det.detect(mpi)
    dt = (time.time() - t) * 1000
    print('  OK  推理 %.1f ms, 检测到 %d 张脸' % (dt, len(res.detections)))
    for d in res.detections[:3]:
        bb = d.bounding_box
        print('     bbox=(%d,%d,%d,%d) score=%.3f' % (
            bb.origin_x, bb.origin_y, bb.width, bb.height, d.categories[0].score))
except Exception as e:
    print('  FAIL', type(e).__name__, str(e)[:200])

print()
print('=== 2. PoseLandmarker (33 关键点) ===')
try:
    opts = vision.PoseLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=POSE),
        running_mode=vision.RunningMode.IMAGE,
        num_poses=1)
    pl = vision.PoseLandmarker.create_from_options(opts)
    t = time.time()
    res = pl.detect(mpi)
    dt = (time.time() - t) * 1000
    n = len(res.pose_landmarks[0]) if res.pose_landmarks else 0
    print('  OK  推理 %.1f ms, %d 个关键点' % (dt, n))
    if n:
        print('     前 5 点:', [(round(p.x, 3), round(p.y, 3)) for p in res.pose_landmarks[0][:5]])
except Exception as e:
    print('  FAIL', type(e).__name__, str(e)[:200])

print()
print('=== 3. HandLandmarker (21 关键点) ===')
try:
    opts = vision.HandLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=HAND),
        running_mode=vision.RunningMode.IMAGE,
        num_hands=2)
    hl = vision.HandLandmarker.create_from_options(opts)
    t = time.time()
    res = hl.detect(mpi)
    dt = (time.time() - t) * 1000
    n = len(res.hand_landmarks[0]) if res.hand_landmarks else 0
    print('  OK  推理 %.1f ms, %d 只手 / %d 关键点' % (dt, len(res.hand_landmarks), n))
except Exception as e:
    print('  FAIL', type(e).__name__, str(e)[:200])

print()
print('=== 4. 性能：连续 30 帧 FaceDetector ===')
try:
    opts = vision.FaceDetectorOptions(
        base_options=mp_python.BaseOptions(model_asset_path=FACE),
        running_mode=vision.RunningMode.IMAGE)
    det = vision.FaceDetector.create_from_options(opts)
    t = time.time()
    for _ in range(30):
        det.detect(mpi)
    dt = (time.time() - t) / 30 * 1000
    print('  平均 %.1f ms/帧  →  %.1f FPS' % (dt, 1000 / dt))
except Exception as e:
    print('  FAIL', type(e).__name__, str(e)[:150])
