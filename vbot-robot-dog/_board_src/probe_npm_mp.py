import urllib.request, socket
socket.setdefaulttimeout(12)

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    return urllib.request.urlopen(req, timeout=12)

alt = [
    ('npmmirror-face_det', 'https://registry.npmmirror.com/@mediapipe/face_detection'),
    ('unpkg-face_det',     'https://unpkg.com/@mediapipe/face_detection/package.json'),
    ('jsdelivr',           'https://cdn.jsdelivr.net/npm/@mediapipe/face_detection/package.json'),
    ('bootcdn',            'https://cdn.bootcdn.net/ajax/libs/'),
]
for name, url in alt:
    try:
        r = get(url)
        body = r.read(400)
        print('OK   %-20s %s len=%s' % (name, r.status, r.headers.get('Content-Length')))
    except Exception as e:
        print('FAIL %-20s %s %s' % (name, type(e).__name__, str(e)[:40]))
