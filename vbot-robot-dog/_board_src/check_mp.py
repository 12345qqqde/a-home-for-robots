import os, sys
import numpy as np

print('=== mediapipe 版本 ===')
import mediapipe as mp
print('mediapipe', mp.__version__)

print()
print('=== 打包的模型文件 ===')
mp_dir = os.path.dirname(mp.__file__)
found = []
for root, dirs, files in os.walk(mp_dir):
    for f in files:
        if f.endswith(('.tflite', '.binarypb', '.task', '.lite')):
            p = os.path.join(root, f)
            found.append((os.path.relpath(p, mp_dir), os.path.getsize(p)))
for name, sz in sorted(found, key=lambda x: -x[1])[:25]:
    print('  %9d  %s' % (sz, name))
print('  total model files:', len(found))

print()
print('=== API 可用性 ===')
for attr in ['solutions', 'tasks']:
    print('  mp.%s: %s' % (attr, hasattr(mp, attr)))
if hasattr(mp, 'solutions'):
    for s in ['face_detection', 'face_mesh', 'hands', 'pose', 'holistic']:
        print('    solutions.%s: %s' % (s, hasattr(mp.solutions, s)))
if hasattr(mp, 'tasks'):
    print('    tasks.vision:', hasattr(mp.tasks, 'vision'))
    if hasattr(mp.tasks, 'vision'):
        for v in ['FaceDetector', 'FaceLandmarker', 'HandLandmarker', 'PoseLandmarker']:
            print('      %s: %s' % (v, hasattr(mp.tasks.vision, v)))
