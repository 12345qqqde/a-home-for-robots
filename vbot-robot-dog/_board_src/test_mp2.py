import os, time
import numpy as np
import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

M = '/tmp/npm_mp'
FACE = M + '/face_detection__face_detection_short_range.tflite'

img = np.zeros((480, 640, 3), dtype=np.uint8)
img[:] = (120, 130, 140)
cv2.circle(img, (320, 200), 90, (200, 180, 160), -1)
cv2.circle(img, (290, 180), 12, (40, 40, 40), -1)
cv2.circle(img, (350, 180), 12, (40, 40, 40), -1)
cv2.ellipse(img, (320, 240), (30, 12), 0, 0, 180, (60, 60, 60), 3)
rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
mpi = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

print('=== FaceDetector + NormalizationOptions ===')
try:
    opts = vision.FaceDetectorOptions(
        base_options=mp_python.BaseOptions(model_asset_path=FACE),
        running_mode=vision.RunningMode.IMAGE,
        min_detection_confidence=0.3,
        # 旧版 tflite 无内嵌归一化元数据，需显式给
        normalization_options=vision.NormalizationOptions(
            mean=[0.0, 0.0, 0.0], std=[255.0, 255.0, 255.0]))
    det = vision.FaceDetector.create_from_options(opts)
    t = time.time()
    res = det.detect(mpi)
    dt = (time.time() - t) * 1000
    print('  OK  %.1f ms, %d 张脸' % (dt, len(res.detections)))
    for d in res.detections[:3]:
        bb = d.bounding_box
        print('     bbox=(%d,%d,%d,%d) score=%.3f' % (
            bb.origin_x, bb.origin_y, bb.width, bb.height, d.categories[0].score))
    # 关键点（6 个：双眼、鼻尖、双嘴角、双耳）
    if res.detections and res.detections[0].keypoints:
        kp = res.detections[0].keypoints
        print('     关键点 %d 个: %s' % (len(kp), [(round(k.x, 3), round(k.y, 3)) for k in kp[:6]]))
except Exception as e:
    print('  FAIL', type(e).__name__, str(e)[:220])

print()
print('=== 性能：30 帧 ===')
try:
    opts = vision.FaceDetectorOptions(
        base_options=mp_python.BaseOptions(model_asset_path=FACE),
        running_mode=vision.RunningMode.IMAGE,
        min_detection_confidence=0.3,
        normalization_options=vision.NormalizationOptions(
            mean=[0.0, 0.0, 0.0], std=[255.0, 255.0, 255.0]))
    det = vision.FaceDetector.create_from_options(opts)
    t = time.time()
    for _ in range(30):
        det.detect(mpi)
    dt = (time.time() - t) / 30 * 1000
    print('  平均 %.1f ms/帧 → %.1f FPS' % (dt, 1000 / dt))
except Exception as e:
    print('  FAIL', type(e).__name__, str(e)[:150])

print()
print('=== 姿态/手部：tflite 能否直接用 onnxruntime 加载 ===')
import onnxruntime as ort
print('  onnxruntime', ort.__version__)
for f in ['pose__pose_landmark_lite.tflite', 'hands__hand_landmark_lite.tflite']:
    p = M + '/' + f
    print('  %s  %d bytes' % (f, os.path.getsize(p)))
print('  (tflite 非 onnx，需 tf/mediapipe legacy solutions；新版 tasks API 只吃 .task)')

print()
print('=== 备选：板端 BPU 现成姿态模型 ===')
for f in ['/opt/hobot/model/s600/basic/yolo11n_pose_nashp_640x640_nv12.hbm',
          '/opt/tros/jazzy/lib/mono2d_body_detection/config/yolo11n_pose_nashp_640x640_nv12.hbm',
          '/opt/tros/jazzy/lib/reid/config/reid.hbm']:
    print('  %s  %s' % ('OK ' if os.path.exists(f) else 'NO ', f))
