import urllib.request, json, socket, re
socket.setdefaulttimeout(20)

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    return urllib.request.urlopen(req, timeout=20)

MIRROR = 'https://mirrors.cloud.tencent.com/pypi/simple/'

print('=== 腾讯镜像上的人脸相关包 ===')
for pkg in ['insightface', 'facenet-pytorch', 'mtcnn', 'retina-face',
            'face-recognition', 'dlib', 'mediapipe', 'onnxruntime',
            'opencv-contrib-python', 'face-alignment', 'arcface']:
    try:
        r = get(MIRROR + pkg + '/')
        txt = r.read().decode('utf-8', 'replace')
        names = re.findall(r'>([^<]+\.whl)<', txt)
        print('[%-24s] %d wheels' % (pkg, len(names)))
        if names:
            print('     latest: %s' % names[-1])
    except Exception as e:
        print('[%-24s] FAIL %s' % (pkg, type(e).__name__))

print()
print('=== mediapipe 是否含人脸模型（板端 arm64） ===')
try:
    r = get(MIRROR + 'mediapipe/')
    txt = r.read().decode('utf-8', 'replace')
    names = re.findall(r'>([^<]+\.whl)<', txt)
    arm = [n for n in names if 'aarch64' in n or 'arm64' in n]
    print('  total %d wheels, aarch64: %d' % (len(names), len(arm)))
    for n in arm[-3:]:
        print('     %s' % n)
except Exception as e:
    print('  FAIL', type(e).__name__, str(e)[:50])
