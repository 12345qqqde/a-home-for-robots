# -*- coding: utf-8 -*-
"""GitHub API 调研：自动巡逻机器狗相关开源仓库（走 api.github.com，本机可达）。"""
import json, time, base64, urllib.request, sys

def gh(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "patrol-research", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)

def repo_info(full):
    try:
        d = gh("https://api.github.com/repos/" + full)
        return {"full": full, "desc": (d.get("description") or "")[:140],
                "stars": d.get("stargazers_count"), "lang": d.get("language"),
                "topics": ",".join((d.get("topics") or [])[:8]),
                "push": (d.get("pushed_at") or "")[:10], "ok": True}
    except Exception as e:
        return {"full": full, "ok": False, "err": str(e)[:80]}

def readme_head(full, n=2200):
    try:
        d = gh("https://api.github.com/repos/%s/readme" % full)
        txt = base64.b64decode(d.get("content") or "").decode("utf-8", "ignore")
        return txt[:n]
    except Exception as e:
        return "(readme fetch failed: %s)" % str(e)[:60]

def search(q, n=6):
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

if True:
    print("==== SEARCH: quadruped navigation ====")
    for l in search("quadruped navigation ros"):
        print(" ", l)
    time.sleep(2)
    print("==== SEARCH: robot dog patrol ====")
    for l in search("robot dog patrol"):
        print(" ", l)
    time.sleep(2)
    print("==== SEARCH: quadruped ros2 slam ====")
    for l in search("quadruped ros2 slam nav2"):
        print(" ", l)
    time.sleep(2)
    print("==== SEARCH: waypoint patrol robot ====")
    for l in search("waypoint patrol robot ros"):
        print(" ", l)

    print("\n==== REPO LOOKUPS ====")
    for full in ["quangduongtran/CHAMP",
                 "unitreerobotics/unitree_guide",
                 "unitreerobotics/unitree_ros",
                 "boston-dynamics/spot-sdk",
                 "ros-navigation/navigation2",
                 "leggedrobotics/legged_control",
                 "ANYbotics/ANYmal"]:
        print(json.dumps(repo_info(full), ensure_ascii=False))

    print("\n==== README HEADS (核心几个) ====")
    for full in ["quangduongtran/CHAMP", "unitreerobotics/unitree_guide",
                 "boston-dynamics/spot-sdk"]:
        print("----- %s -----" % full)
        print(readme_head(full))
        print()
        time.sleep(1)
