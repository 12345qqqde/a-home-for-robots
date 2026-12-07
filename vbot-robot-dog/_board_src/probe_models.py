import urllib.request, socket
socket.setdefaulttimeout(15)
tests = [
    ('hf-mirror',      'https://hf-mirror.com'),
    ('modelscope',     'https://modelscope.cn'),
    ('openi',          'https://openi.pcl.ac.cn'),
    ('hf-yunet',       'https://hf-mirror.com/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx'),
    ('gitee-download', 'https://gitee.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx?download=1'),
    ('gitee-blob',     'https://gitee.com/opencv/opencv_zoo/blob/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx'),
]
for name, url in tests:
    try:
        r = urllib.request.urlopen(url, timeout=15)
        cl = r.headers.get('Content-Length')
        head = r.read(64)
        print('OK   %-16s %s  len=%s  magic=%s' % (name, r.status, cl, head[:8]))
    except Exception as e:
        print('FAIL %-16s %s %s' % (name, type(e).__name__, str(e)[:50]))
