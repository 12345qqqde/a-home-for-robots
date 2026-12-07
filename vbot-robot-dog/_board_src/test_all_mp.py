import time
import numpy as np
import cv2
import mediapipe as mp

print('mediapipe', mp.__version__)
print()

# 用 mediapipe 自带的测试图（若有），否则用真实感更强的合成图
import os, glob
cands = []
for root in ['/usr/local/lib/python3.12/dist-packages/mediapipe',
             '/usr/local/lib/python3.12/dist-packages']:
    for ext in ('*.jpg', '*.png', '*.jpeg'):
        cands += glob.glob(os.path.join(root, '**', ext), recursive=True)
print('板端可用测试图: %d 张' % len(cands))
for c in cands[:5]:
    print('   ', c, os.path.getsize(c))

img = None
if cands:
    for c in cands:
        t = cv2.imread(c)
        if t is not None and t.shape[0] > 100:
            img = t
            print('使用:', c, img.shape)
            break

if img is None:
    print('无测试图，用合成图（预期检测不到人脸）')
    img = np.zeros((480, 640, 3), dtype=np.uint8)
    img[:] = (120, 130, 140)
    cv2.circle(img, (320, 200), 90, (200, 180, 160), -1)
    cv2.circle(img, (290, 180), 12, (40, 40, 40), -1)
    cv2.circle(img, (350, 180), 12, (40, 40, 40), -1)

rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)

tests = [
    ('FaceDetection', lambda: mp.solutions.face_detection.FaceDetection(
        model_selection=0, min_detection_confidence=0.3)),
    ('FaceMesh', lambda: mp.solutions.face_mesh.FaceMesh(
        max_num_faces=1, min_detection_confidence=0.3)),
    ('Pose', lambda: mp.solutions.pose.Pose(
        model_complexity=0, min_detection_confidence=0.3)),
    ('Hands', lambda: mp.solutions.hands.Hands(
        max_num_hands=2, min_detection_confidence=0.3)),
]

for name, mk in tests:
    print('=== %s ===' % name)
    try:
        with mk() as sol:
            t = time.time()
            res = sol.process(rgb)
            dt = (time.time() - t) * 1000
            detail = ''
            if name == 'FaceDetection':
                n = len(res.detections) if res.detections else 0
                detail = '%d 张脸' % n
                if n:
                    d = res.detections[0]
                    bb = d.location_data.relative_bounding_box
                    detail += '  bbox=(%.3f,%.3f,%.3f,%.3f) score=%.3f kp=%d' % (
                        bb.xmin, bb.ymin, bb.width, bb.height,
                        d.score[0], len(d.location_data.relative_keypoints))
            elif name == 'FaceMesh':
                n = len(res.multi_face_landmarks[0].landmark) if res.multi_face_landmarks else 0
                detail = '%d 关键点' % n
            elif name == 'Pose':
                n = len(res.pose_landmarks.landmark) if res.pose_landmarks else 0
                detail = '%d 关键点' % n
                if n:
                    lm = res.pose_landmarks.landmark
                    detail += '  nose=(%.3f,%.3f) l_wrist=(%.3f,%.3f)' % (
                        lm[0].x, lm[0].y, lm[15].x, lm[15].y)
            elif name == 'Hands':
                n = len(res.multi_hand_landmarks) if res.multi_hand_landmarks else 0
                detail = '%d 只手' % n
            print('  OK  %6.1f ms  %s' % (dt, detail))
    except Exception as e:
        print('  FAIL', type(e).__name__, str(e)[:150])
    print()

print('=== 性能：FaceDetection 连续 50 帧 ===')
try:
    with mp.solutions.face_detection.FaceDetection(
            model_selection=0, min_detection_confidence=0.3) as fd:
        t = time.time()
        for _ in range(50):
            fd.process(rgb)
        dt = (time.time() - t) / 50 * 1000
        print('  %.1f ms/帧 → %.1f FPS' % (dt, 1000 / dt))
except Exception as e:
    print('  FAIL', type(e).__name__, str(e)[:120])

print()
print('=== Pose 连续 50 帧 ===')
try:
    with mp.solutions.pose.Pose(model_complexity=0,
                                min_detection_confidence=0.3) as p:
        t = time.time()
        for _ in range(50):
            p.process(rgb)
        dt = (time.time() - t) / 50 * 1000
        print('  %.1f ms/帧 → %.1f FPS' % (dt, 1000 / dt))
except Exception as e:
    print('  FAIL', type(e).__name__, str(e)[:120])
