import time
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

print('=== ImageProcessingOptions 字段 ===')
import inspect
print(' ', [k for k in inspect.signature(vision.ImageProcessingOptions).parameters])

print()
print('=== 方案 A: 手动归一化后再喂 ===')
try:
    opts = vision.FaceDetectorOptions(
        base_options=mp_python.BaseOptions(model_asset_path=FACE),
        running_mode=vision.RunningMode.IMAGE,
        min_detection_confidence=0.3)
    det = vision.FaceDetector.create_from_options(opts)
    # 模型要 float32 输入 → 归一化到 0-1
    norm = (rgb.astype(np.float32) / 255.0)
    try:
        mi2 = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(norm))
        res = det.detect(mi2)
        print('  float 喂入 OK, %d 张脸' % len(res.detections))
    except Exception as e1:
        print('  float 喂入失败:', type(e1).__name__, str(e1)[:120])
        # 试 ImageProcessingOptions
        try:
            ipo = vision.ImageProcessingOptions()
            res = det.detect(mpi, ipo)
            print('  ImageProcessingOptions OK, %d 张脸' % len(res.detections))
        except Exception as e2:
            print('  IPO 也失败:', type(e2).__name__, str(e2)[:120])
except Exception as e:
    print('  FAIL', type(e).__name__, str(e)[:200])

print()
print('=== 方案 B: 试 full_range 模型（可能自带元数据）===')
for f in ['face_detection__face_detection_full_range.tflite',
          'face_detection__face_detection_full_range_sparse.tflite']:
    try:
        opts = vision.FaceDetectorOptions(
            base_options=mp_python.BaseOptions(model_asset_path=M + '/' + f),
            running_mode=vision.RunningMode.IMAGE,
            min_detection_confidence=0.3)
        det = vision.FaceDetector.create_from_options(opts)
        res = det.detect(mpi)
        print('  OK  %-46s %d 张脸' % (f, len(res.detections)))
    except Exception as e:
        print('  FAIL %-46s %s' % (f, str(e)[:70]))

print()
print('=== 方案 C: legacy solutions API（用 .binarypb + tflite）===')
print('  mp.solutions 是否存在:', hasattr(mp, 'solutions'))
print('  (1.3.0 已移除 solutions，只剩 tasks)')
