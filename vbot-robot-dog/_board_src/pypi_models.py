import urllib.request, json, socket, zipfile, io, os
socket.setdefaulttimeout(25)

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    return urllib.request.urlopen(req, timeout=25)

# PyPI 上带人脸模型的包（模型文件打进 wheel）
candidates = [
    'face-detection-yunet',
    'opencv-zoo-models',
    'yunet',
    'facenet-pytorch',
    'face-recognition-models',
    'mtcnn',
    'retina-face',
    'insightface',
]

print('=== 查 PyPI 包是否含 onnx 模型 ===')
for pkg in candidates:
    try:
        r = get('https://pypi.org/pypi/%s/json' % pkg)
        d = json.loads(r.read().decode('utf-8'))
        info = d.get('info', {})
        ver = info.get('version')
        urls = d.get('urls', [])
        print('[%s] v%s  files=%d  %s' % (pkg, ver, len(urls), (info.get('summary') or '')[:45]))
        for u in urls[:3]:
            print('     %s  %s' % (u.get('filename'), u.get('size')))
    except Exception as e:
        print('[%s] -- %s' % (pkg, type(e).__name__))

print()
print('=== 查腾讯 PyPI 镜像上的 opencv 相关包 ===')
for pkg in ['opencv-contrib-python', 'opencv-python']:
    try:
        r = get('https://mirrors.cloud.tencent.com/pypi/simple/%s/' % pkg)
        txt = r.read().decode('utf-8', 'replace')
        n = txt.count('.whl')
        print('[%s] %d wheels' % (pkg, n))
    except Exception as e:
        print('[%s] FAIL %s' % (pkg, type(e).__name__))
