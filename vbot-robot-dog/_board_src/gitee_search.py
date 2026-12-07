import urllib.request, json, socket
socket.setdefaulttimeout(15)

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    return urllib.request.urlopen(req, timeout=15)

print('=== gitee 仓库搜索 ===')
for kw in ['yunet', 'sface', 'opencv_zoo', 'insightface']:
    try:
        r = get('https://gitee.com/api/v5/search/repositories?q=%s&per_page=10' % kw)
        d = json.loads(r.read().decode('utf-8'))
        print('[%s] %d hits' % (kw, len(d)))
        for m in d[:10]:
            print('   %-52s %s' % (m.get('full_name'), (m.get('description') or '')[:38]))
    except Exception as e:
        print('[%s] FAIL %s %s' % (kw, type(e).__name__, str(e)[:40]))
    print()
