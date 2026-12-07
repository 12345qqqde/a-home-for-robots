# -*- coding: utf-8 -*-
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
import json, time, base64, urllib.request, ssl
_CTX = ssl._create_unverified_context()

def gh(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "patrol-research", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=25, context=_CTX) as r:
        return json.load(r)

def repo_info(full):
    try:
        d = gh("https://api.github.com/repos/" + full)
        return "★%s %s %s pushed %s" % (d.get("stargazers_count"), d.get("language"),
                                        (d.get("description") or "")[:100],
                                        (d.get("pushed_at") or "")[:10])
    except Exception as e:
        return "(repo fail: %s)" % str(e)[:60]

def readme_head(full, n=2400):
    try:
        d = gh("https://api.github.com/repos/%s/readme" % full)
        txt = base64.b64decode(d.get("content") or "").decode("utf-8", "ignore")
        return txt[:n]
    except Exception as e:
        return "(fail: %s)" % str(e)[:60]

for full in ["chvmp/champ", "khaledgabr77/unitree_go2_ros2"]:
    print("== %s: %s" % (full, repo_info(full)))
    print(readme_head(full))
    print()
    time.sleep(1)
