import urllib.request, json, socket
socket.setdefaulttimeout(20)

print('=== ModelScope 搜索 yunet / sface ===')
for kw in ['yunet', 'sface', 'face_detection']:
    url = ('https://modelscope.cn/api/v1/dolphin/models'
           '?PageSize=10&PageNumber=1&Name=%s' % kw)
    try:
        r = urllib.request.urlopen(url, timeout=20)
        d = json.loads(r.read().decode('utf-8'))
        models = (d.get('Data') or {}).get('Model', {}).get('Models') or []
        print('  %-14s -> %d hits' % (kw, len(models)))
        for m in models[:6]:
            print('      %s  (%s)' % (m.get('Path') + '/' + m.get('Name'),
                                       m.get('ChineseName', '')[:30]))
    except Exception as e:
        print('  %-14s FAIL %s %s' % (kw, type(e).__name__, str(e)[:50]))

print()
print('=== openi 搜索 ===')
try:
    r = urllib.request.urlopen('https://openi.pcl.ac.cn/api/v1/repos/search?q=yunet&limit=5', timeout=20)
    print('  status', r.status, r.read()[:300])
except Exception as e:
    print('  FAIL', type(e).__name__, str(e)[:60])
