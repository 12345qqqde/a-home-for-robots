import urllib.request, json, socket, os, tarfile, io
socket.setdefaulttimeout(30)

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    return urllib.request.urlopen(req, timeout=30)

REG = 'https://registry.npmmirror.com/'

PKGS = [
    '@mediapipe/face_detection',
    '@mediapipe/face_mesh',
    '@mediapipe/pose',
    '@mediapipe/hands',
]

os.makedirs('/tmp/npm_mp', exist_ok=True)

for pkg in PKGS:
    print('=== %s ===' % pkg)
    try:
        r = get(REG + pkg)
        d = json.loads(r.read().decode('utf-8'))
        latest = d.get('dist-tags', {}).get('latest')
        print('  latest:', latest)
        tarball = d['versions'][latest]['dist']['tarball']
        tarball = tarball.replace('https://registry.npmjs.org/', REG)
        print('  tarball:', tarball)
        rr = get(tarball)
        raw = rr.read()
        print('  size: %d bytes' % len(raw))
        tf = tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz')
        models = [m for m in tf.getmembers()
                  if m.name.endswith(('.tflite', '.binarypb', '.task'))]
        for m in models:
            print('     %9d  %s' % (m.size, m.name))
        # 解出所有模型文件
        for m in models:
            base = os.path.basename(m.name)
            out = '/tmp/npm_mp/%s__%s' % (pkg.split('/')[-1], base)
            with open(out, 'wb') as fh:
                fh.write(tf.extractfile(m).read())
            print('     saved ->', out)
    except Exception as e:
        print('  FAIL', type(e).__name__, str(e)[:60])
    print()
