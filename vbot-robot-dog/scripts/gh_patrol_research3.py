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

def readme_head(full, n=2600):
    try:
        d = gh("https://api.github.com/repos/%s/readme" % full)
        txt = base64.b64decode(d.get("content") or "").decode("utf-8", "ignore")
        return txt[:n]
    except Exception as e:
        return "(fail: %s)" % str(e)[:60]

for full in ["botbotrobotics/BotBrain",
             "gcairone/exploration_go2",
             "Manas-arumalla/autonomous-go2-inspection",
             "rampuriajainam/ros2-nav-patroller",
             "mvipin/trotbot"]:
    print("\n----- README: %s -----" % full)
    print(readme_head(full))
    time.sleep(1)
