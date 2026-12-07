import urllib.request, socket
socket.setdefaulttimeout(20)

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    return urllib.request.urlopen(req, timeout=20)

MODELS = {
    'face_detector': 'https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite',
    'face_landmarker': 'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task',
    'pose_landmarker_lite': 'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task',
    'hand_landmarker': 'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task',
}

print('=== Google 存储可达性 ===')
for name, url in MODELS.items():
    try:
        r = get(url)
        print('  OK   %-20s %s  len=%s' % (name, r.status, r.headers.get('Content-Length')))
    except Exception as e:
        print('  FAIL %-20s %s %s' % (name, type(e).__name__, str(e)[:45]))

print()
print('=== 国内可能的中转 ===')
alt = {
    'gitee-mediapipe': 'https://gitee.com/search?q=blaze_face_short_range.tflite',
    'jsdelivr-gh': 'https://cdn.jsdelivr.net/gh/google-ai-edge/mediapipe-samples@main/README.md',
    'unpkg': 'https://unpkg.com/@mediapipe/face_detection/face_detection.js',
    'npmmirror': 'https://registry.npmmirror.com/@mediapipe/face_detection',
}
for name, url in alt.items():
    try:
        r = get(url)
        print('  OK   %-20s %s len=%s' % (name, r.status, r.headers.get('Content-Length')))
    except Exception as e:
        print('  FAIL %-20s %s %s' % (name, type(e).__name__, str(e)[:45]))
