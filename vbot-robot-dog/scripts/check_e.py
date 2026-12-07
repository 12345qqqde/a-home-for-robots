import json, time, urllib.request
h = urllib.request.urlopen('http://127.0.0.1:8900/', timeout=15).read().decode('utf-8')
print('html len', len(h))
for k in ('id="auto"', 'pollAuto', 'L2_BASE', 'aMic', 'SpeechRecognition', 'railR', 'aSay'):
    print(' ', k, k in h)
t = time.time()
d = json.loads(urllib.request.urlopen('http://127.0.0.1:8771/api/brain', timeout=20).read())
print('brain ms', int((time.time() - t) * 1000))
a = d.get('auto') or {}
print('auto:', json.dumps({k: a.get(k) for k in
      ('auto', 'hz_l0', 'hz_l1', 'charging', 'front', 'front_nth', 'front_n', 'block', 'out')},
      ensure_ascii=False))
print('L2:', json.dumps({k: d.get(k) for k in ('running', 'ticks', 'no_gpt', 'err', 'fallbacks')},
                        ensure_ascii=False))
print('last:', json.dumps(d.get('last'), ensure_ascii=False))