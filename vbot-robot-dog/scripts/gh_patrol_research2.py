# -*- coding: utf-8 -*-
"""第二轮：抓巡逻相关仓库 README + 找 CHAMP。"""
import json, time, base64, urllib.request, urllib.parse

def gh(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "patrol-research", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)

def readme_head(full, n=2600):
    try:
        d = gh("https://api.github.com/repos/%s/readme" % full)
        txt = base64.b64decode(d.get("content") or "").decode("utf-8", "ignore")
        return txt[:n]
    except Exception as e:
        return "(fail: %s)" % str(e)[:60]

def search(q, n=5):
    out = []
    try:
        d = gh("https://api.github.com/search/repositories?q=%s&sort=stars&per_page=%d"
               % (urllib.parse.quote(q), n))
        for it in d.get("items", []):
            out.append("%s  ★%s  %s" % (it["full_name"], it.get("stargazers_count"),
                                        (it.get("description") or "")[:90]))
    except Exception as e:
        out.append("search fail: %s" % str(e)[:80])
    return out

print("==== SEARCH champ quadruped ====")
for l in search("champ quadruped controller"):
    print(" ", l)
time.sleep(2)
print("==== SEARCH quadruped mpc controller ====")
for l in search("quadruped mpc gait controller"):
    print(" ", l)

for full in ["botbotrobotics/BotBrain",
             "gcairone/exploration_go2",
             "Manas-arumalla/autonomous-go2-inspection",
             "rampuriajainam/ros2-nav-patroller"]:
    print("\n----- README: %s -----" % full)
    print(readme_head(full))
    time.sleep(1)
