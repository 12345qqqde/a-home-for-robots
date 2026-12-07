import time
import numpy as np
import cv2
import mediapipe as mp

print('mediapipe', mp.__version__)

# 合成测试图：人脸状图案
img = np.zeros((480, 640, 3), dtype=np.uint8)
img[:] = (120, 130, 140)
cv2.circle(img, (320, 200), 90, (200, 180, 160), -1)
cv2.circle(img, (290, 180), 12, (40, 40, 40), -1)
cv2.circle(img, (350, 180), 12, (40, 40, 40), -1)
cv2.ellipse(img, (320, 240), (30, 12), 0, 0, 180, (60, 60, 60), 3)
rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)

print()
print('=== 1. FaceDetection (solutions) ===')
try:
    with mp.solutions.face_detection.FaceDetection(
            model_selection=0, min_detection_confidence=0.3) as fd:
        t = time.time()
        res = fd.process(rgb)
        dt = (time.time() - t) * 1000
        n = len(res.detections) if res.detections else 0
        print('  OK  %.1f ms, %d 张脸' % (dt, n))
        if n:
            d = res.detections[0]
            bb = d.location_data.relative_bounding_box
            print('     bbox=(%.3f,%.3f,%.3f,%.3f) score=%.3f' % (
                bb.xmin, bb.ymin, bb.width, bb.height, d.score[0]))
            kp = d.location_data.relative_keypoints
            print('     关键点 %d 个 (右眼/左眼/鼻/嘴/右耳/左耳)' % len(kp))
            print('     前3:', [(round(k.x, 3), round(k.y, 3)) for k in kp[:3]])
except Exception as e:
    print('  FAIL', type(e).__name__, str(e)[:200])

print()
print('=== 2. Pose (33 关键点) ===')
try:
    with mp.solutions.pose.Pose(
            model_complexity=0, min_detection_confidence=0.3) as p:
        t = time.time()
        res = p.process(rgb)
        dt = (time.time() - t) * 1000
        n = len(res.pose_landmarks.landmark) if res.pose_landmarks else 0
        print('  OK  %.1f ms, %d 关键点' % (dt, n))
        if n:
            lm = res.pose_landmarks.landmark
            names = ['nose', 'left_shoulder', 'right_shoulder',
                     'left_elbow', 'right_elbow', 'left_wrist', 'right_wrist']
            idx = [0, 11, 12, 13, 14, 15, 16]
            for nm, i in zip(names, idx):
                print('     %-16s (%.3f, %.3f) vis=%.2f' % (
                    nm, lm[i].x, lm[i].y, lm[i].visibility))
except Exception as e:
    print('  FAIL', type(e).__name__, str(e)[:200])

print()
print('=== 3. Hands (21 关键点) ===')
try:
    with mp.solutions.hands.Hands(
            max_num_hands=2, min_detection_confidence=0.3) as h:
        t = time.time()
        res = h.process(rgb)
        dt = (time.time() - t) * 1000
        n = len(res.multi_hand_landmarks) if res.multi_hand_landmarks else 0
        print('  OK  %.1f ms, %d 只手' % (dt, n))
except Exception as e:
    print('  FAIL', type(e).__name__, str(e)[:200])

print()
print('=== 4. FaceMesh (468 关键点) ===')
try:
    with mp.solutions.face_mesh.FaceMesh(
            max_num_faces=1, min_detection_confidence=0.3) as fm:
        t = time.time()
        res = fm.process(rgb)
        dt = (time.time() - t) * 1000
        n = len(res.multi_face_landmarks[0].landmark) if res.multi_face_landmarks else 0
        print('  OK  %.1f ms, %d 关键点' % (dt, n))
except Exception as e:
    print('  FAIL', type(e).__name__, str(e)[:200])

print()
print('=== 5. 连续 30 帧性能 ===')
try:
    with mp.solutions.face_detection.FaceDetection(
            model_selection=0, min_detection_confidence=0.3) as fd:
        t = time.time()
        for _ in range(30):
            fd.process(rgb)
        dt = (time.time() - t) / 30 * 1000
        print('  FaceDetection: %.1f ms/帧 → %.1f FPS' % (dt, 1000 / dt))
except Exception as e:
    print('  FAIL', type(e).__name__, str(e)[:150])
