# -*- coding: utf-8 -*-
"""修正大屏「取图积压导致永久断流」：把 submit-every-loop 的无限队列改成每轮等齐再下一轮。"""
import io

P = r"D:\视觉抓取\bigscreen\server.py"
src = io.open(P, encoding="utf-8-sig").read()

# 1) 断流阈值 3s -> 6s（可配），慢链路下 3s 会误报
src = src.replace('"stale": {k: (v > 3.0) for k, v in ages.items()},',
                  '"stale": {k: (v > STALE_S) for k, v in ages.items()},')
src = src.replace('# 断流判定：超过 3s 没拿到新数据就是断，必须让前端看得见',
                  '# 断流判定：超过 STALE_S 没拿到新数据就是断，必须让前端看得见')

# 2) 视觉新鲜度 4s -> 8s
src = src.replace('if now - min(tl, tr) > 4.0:   # 热点 RTT 200ms+，双目两帧取回来本身要 1-2s，4s 才算真的断',
                  'if now - min(tl, tr) > 8.0:   # 慢链路下单次取图可达数秒，8s 未更新才算真的断')

# 3) img_loop：每轮最多两个在途请求，等齐/超时取消后再进下一轮
old_img = '''def img_loop():
    """左右目并发取图：热点 RTT 200ms+，串行会拖到 2s 才凑齐一对。"""
    ex = cf.ThreadPoolExecutor(max_workers=2)

    def fetch(ep):
        return http_bytes(f"{DOG}/api/{ep}.jpg")

    while True:
        futs = {k: ex.submit(fetch, ep) for k, ep in (("left", "left"), ("right", "right"))}
        ok_any = False
        for key, fu in futs.items():
            try:
                b = fu.result(timeout=8)
                with SH["lock"]:
                    SH[key] = b
                    SH["t"][key] = time.time()
                ok_any = True
            except Exception:
                mark_err("img", f"双目图获取失败({key})")
        if all(k in SH["t"] and time.time() - SH["t"][k] < 4 for k in ("left", "right")):
            SH["err"].pop("img", None)
        time.sleep(0.3)
'''
new_img = '''def img_loop():
    """左右目并发取图，但每轮必须等两路都结束才进下一轮。

    旧实现每次循环都 submit、从不等待全部结束 -> 一次慢请求之后线程池队列
    无限积压，之后每张图都排在几百个废弃请求后面，前端从此永久断流。
    现在在途请求硬限制为「一轮 2 个」，慢就慢，不积压。
    """
    ex = cf.ThreadPoolExecutor(max_workers=2)

    def fetch(ep):
        return http_bytes(f"{DOG}/api/{ep}.jpg", timeout=20)   # 慢链路给足 20s

    while True:
        futs = {"left": ex.submit(fetch, "left"), "right": ex.submit(fetch, "right")}
        done, pending = cf.wait(list(futs.values()), timeout=25)
        for key, fu in futs.items():
            if fu in done:
                try:
                    b = fu.result()
                    if b:
                        with SH["lock"]:
                            SH[key] = b
                            SH["t"][key] = time.time()
                except Exception:
                    mark_err("img", f"双目图获取失败({key})")
            else:
                fu.cancel()
        with SH["lock"]:
            tl, tr = SH["t"].get("left"), SH["t"].get("right")
        if tl and tr and time.time() - min(tl, tr) < 10:
            with SH["lock"]:
                SH["err"].pop("img", None)
        time.sleep(0.5)
'''
assert old_img in src, "img_loop 未匹配"
src = src.replace(old_img, new_img)

# 4) discovery：隧道模式下跳过；断流 20s 才扫；120s 一次；线程 40
old_disc = '''def discovery_loop():
    """狗断流时扫局域网（并发线程池，不做任何伪造数据）。"""
    import concurrent.futures as cf
    global DOG
    while True:
        age = time.time() - SH["t"].get("dog", 0)
        if age > 6:
            ips = [f"{pre}.{i}" for pre in LAN_PREFIXES for i in range(2, 255)]
            found = None
            with cf.ThreadPoolExecutor(160) as ex:
                for res in ex.map(_probe_dog, ips):
                    if res:
                        found = res
                        break
            if found:
                with _discover_lock:
                    if found != DOG:
                        print(f"[bigscreen] 发现机器狗采集器 {found}（自动切换）", flush=True)
                        DOG = found
        time.sleep(15)
'''
new_disc = '''def discovery_loop():
    """狗断流时扫局域网；隧道模式下只可能是链路问题，扫了没用还会制造风暴。"""
    global DOG
    import urllib.parse as _up
    last = 0.0
    while True:
        age = time.time() - SH["t"].get("dog", 0)
        via_tunnel = _up.urlparse(DOG).hostname in ("127.0.0.1", "localhost")
        if (not via_tunnel) and age > 20 and time.time() - last > 120:
            last = time.time()
            ips = [f"{pre}.{i}" for pre in LAN_PREFIXES for i in range(2, 255)]
            found = None
            with cf.ThreadPoolExecutor(40) as ex:
                for res in ex.map(_probe_dog, ips):
                    if res:
                        found = res
                        break
            if found:
                with _discover_lock:
                    if found != DOG:
                        print(f"[bigscreen] 发现机器狗采集器 {found}（自动切换）", flush=True)
                        DOG = found
        time.sleep(15)
'''
assert old_disc in src, "discovery_loop 未匹配"
src = src.replace(old_disc, new_disc)

# 5) STALE_S 常量
assert 'STALE_S' in src
src = src.replace('_discover_lock = threading.Lock()',
                  'STALE_S = float(os.environ.get("BS_STALE_S", "6"))   # 超过它算断流\n_discover_lock = threading.Lock()', 1)

io.open(P, "w", encoding="utf-8", newline="\n").write(src)
import ast
ast.parse(src)
print("PATCH OK  lines:", len(src.splitlines()))
