import urllib.request, json, socket, re
socket.setdefaulttimeout(20)

def get(url, hdrs=None):
    req = urllib.request.Request(url, headers=hdrs or {'User-Agent': 'Mozilla/5.0'})
    return urllib.request.urlopen(req, timeout=20)

print('=== 1. ModelScope 正确搜索 API ===')
for kw in ['yunet', 'sface', 'insightface', 'buffalo']:
    for api in [
        'https://modelscope.cn/api/v1/models?Name=%s&PageSize=10&PageNumber=1' % kw,
        'https://www.modelscope.cn/api/v1/dolphin/models?Name=%s&PageSize=10' % kw,
        'https://modelscope.cn/api/v1/models?PageSize=10&PageNumber=1&Name=%s&SortBy=Default' % kw,
    ]:
        try:
            r = get(api)
            txt = r.read().decode('utf-8', 'replace')
            if txt.strip().startswith('{'):
                d = json.loads(txt)
                models = (d.get('Data') or {}).get('Model', {}).get('Models') or []
                if models:
                    print('  [%s] %d hits' % (kw, len(models)))
                    for m in models[:5]:
                        print('     %s/%s' % (m.get('Path'), m.get('Name')))
                    break
        except Exception as e:
            pass
    else:
        print('  [%s] 无结果' % kw)

print()
print('=== 2. gitee 搜 opencv_zoo 的其他镜像（可能非 LFS） ===')
for repo in ['Hancher/opencv_zoo', 'wyk1818/opencv_zoo', 'mirrors/opencv_zoo',
             'openharmony/opencv_zoo', 'ai-developer/opencv_zoo']:
    try:
        r = get('https://gitee.com/api/v5/repos/%s' % repo)
        d = json.loads(r.read().decode('utf-8'))
        print('  OK   %-32s %s  size=%s' % (repo, d.get('full_name'), d.get('size')))
    except Exception as e:
        print('  FAIL %-32s %s' % (repo, type(e).__name__))

print()
print('=== 3. gitee 搜索 API 找 yunet 仓库 ===')
for kw in ['yunet', 'face_detection_yunet', 'sface']:
    try:
        r = get('https://gitee.com/api/v5/search/repositories?q=%s&per_page=8' % kw)
        d = json.loads(r.read().decode('utf-8'))
        print('  [%s] %d hits' % (kw, len(d)))
        for m in d[:8]:
            print('     %-50s %s' % (m.get('full_name'), (m.get('description') or '')[:40]))
    except Exception as e:
        print('  [%s] FAIL %s %s' % (kw, type(e).__name__, str(e)[:40]))
