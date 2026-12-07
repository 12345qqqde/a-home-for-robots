import mediapipe as mp
from mediapipe.tasks.python import vision
import inspect

print('=== vision 模块里含 Normalization 的名字 ===')
for n in dir(vision):
    if 'orm' in n or 'ption' in n:
        print('  ', n)

print()
print('=== FaceDetectorOptions 的字段 ===')
try:
    sig = inspect.signature(vision.FaceDetectorOptions)
    for k, v in sig.parameters.items():
        print('   %-32s %s' % (k, v.annotation))
except Exception as e:
    print('  FAIL', e)

print()
print('=== mp.tasks.python 下有哪些子模块 ===')
from mediapipe.tasks import python as mpp
for n in dir(mpp):
    if not n.startswith('_'):
        print('  ', n)

print()
print('=== 找 NormalizationOptions 定义位置 ===')
import pkgutil, importlib
for modname in ['mediapipe.tasks.python.vision.core',
                'mediapipe.tasks.python.vision.face_detector',
                'mediapipe.tasks.python.core.base_options',
                'mediapipe.tasks.python.components.containers',
                'mediapipe.tasks.python.vision.image_processor']:
    try:
        m = importlib.import_module(modname)
        hits = [n for n in dir(m) if 'ormal' in n]
        if hits:
            print('  %s -> %s' % (modname, hits))
    except Exception as e:
        print('  %s FAIL %s' % (modname, type(e).__name__))
