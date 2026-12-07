# -*- coding: utf-8 -*-
"""融合收尾：显式 XYZ 轴 + 降低请求压力（ERR_INSUFFICIENT_RESOURCES）+ 图例说明实时性。"""
import io, sys

H = r"D:\视觉抓取\inspect\index.html"
s = io.open(H, encoding="utf-8").read()
n0 = len(s)


def sub1(old, new, tag):
    global s
    if old not in s:
        print("MISS", tag); sys.exit(1)
    s = s.replace(old, new, 1)
    print("ok  ", tag)


# ---- 1. 世界 XYZ 轴（X红 / Y绿 / Z蓝）+ 狗身上的 Z 铅垂线 ----
sub1("""  // 轨迹（渐亮）
  const t = S.trail || [];""",
     """  // —— 世界坐标轴：X 红 / Y 绿 / Z 蓝，每 1m 一个刻度 ——
  const AX = 2.0;
  pushV(0, 0, 0.005, AX, 0, 0.005, [0.95, 0.25, 0.25]);      // +X
  pushV(0, 0, 0.005, 0, AX, 0.005, [0.30, 0.92, 0.45]);      // +Y
  pushV(0, 0, 0.005, 0, 0, AX, [0.35, 0.62, 1.0]);           // +Z
  for (let i = 1; i <= 2; i++) {
    pushV(i, -0.07, 0.005, i, 0.07, 0.005, [0.55, 0.18, 0.18]);
    pushV(-0.07, i, 0.005, 0.07, i, 0.005, [0.18, 0.55, 0.28]);
    pushV(-0.07, 0, i, 0.07, 0, i, [0.20, 0.38, 0.62]);
  }
  // 狗位置的铅垂线，直观看出高度轴
  if (p) pushV(p.x, p.y, 0.02, p.x, p.y, 1.20, [0.22, 0.40, 0.66]);
  // 轨迹（渐亮）
  const t = S.trail || [];""",
     "xyz axes")

# ---- 2. 图例：轴 + 实时性 ----
sub1("""  <div><i style="background:#ffb84d"></i>本体轨迹</div>
</div>""",
     """  <div><i style="background:#ffb84d"></i>本体轨迹</div>
  <div><i style="background:#f24040"></i>X 轴（前）<i style="background:#4dea73;margin-left:8px"></i>Y 轴（左）<i style="background:#599eff;margin-left:8px"></i>Z 轴（上）</div>
  <div id="lgLive" style="color:#35e6d4">点云按时间删除中…</div>
</div>""",
     "legend axes")

# ---- 3. 降请求压力 + 在途守卫 ----
sub1("setInterval(pollState, 500);", "setInterval(pollState, 700);", "state rate")
sub1("setInterval(pollCloud, 350);", "setInterval(pollCloud, 500);", "cloud rate")
sub1("setInterval(pollOccMeta, 700);", "setInterval(pollOccMeta, 1100);", "occ rate")
sub1("setInterval(pollMission, 600);", "setInterval(pollMission, 900);", "mission rate")
sub1("setInterval(pollGone, 400);", "setInterval(pollGone, 600);", "gone rate")

sub1("""function refreshOcc(){
  const im = new Image();
  im.onload = ()=>{ $("occImg").src = im.src; };
  im.src = MI+"/map?t="+Date.now();
}""",
     """let occBusy = false;
function refreshOcc(){
  if (occBusy) return;            // 上一张还没回来就不叠加请求
  occBusy = true;
  const im = new Image();
  const done = ()=>{ occBusy = false; };
  im.onload = ()=>{ $("occImg").src = im.src; done(); };
  im.onerror = done;
  im.src = MI+"/map?t="+Date.now();
}""",
     "occ inflight guard")

# 三个 poll 也加在途守卫
for fn in ("pollGone", "pollOccMeta", "pollMission"):
    old = "async function %s(){" % fn
    if old not in s:
        old = "async function %s() {" % fn
    if old not in s:
        print("MISS guard", fn); sys.exit(1)
    new = ("let %sBusy = false;\nasync function %s(){\n"
           "  if (%sBusy) return; %sBusy = true;\n"
           "  try { await %sInner(); } finally { %sBusy = false; }\n"
           "}\nasync function %sInner(){" % (fn, fn, fn, fn, fn, fn, fn))
    s = s.replace(old, new, 1)
    print("ok   guard", fn)

# ---- 4. 图例实时数字 ----
sub1('    if ($("hGone")) $("hGone").textContent = ((st.decayed || 0)).toLocaleString();',
     '    if ($("hGone")) $("hGone").textContent = ((st.decayed || 0)).toLocaleString();\n'
     '    if ($("lgLive")) $("lgLive").textContent =\n'
     '      `实时：存活 ${(st.points||0).toLocaleString()} · 已删 ${(st.decayed||0).toLocaleString()}`\n'
     '      + ` · 静态 ${(st.static_pts||0).toLocaleString()} · TTL ${st.ttl_dyn||6}s`;',
     "legend live numbers")

io.open(H, "w", encoding="utf-8", newline="\n").write(s)
print("\nHTML %d -> %d" % (n0, len(s)))

# ---- 5. dog_patrol：stale 分支也刷新 lidar_age，别显示 5 分钟前的 0.15s ----
P = r"D:\视觉抓取\robot_dog\robot_dog\dog_patrol.py"
t = io.open(P, encoding="utf-8").read()
old = '''                        self.map_meta["ts"] = round(time.time(), 1)
                        self.map_meta["stale"] = True'''
new = '''                        self.map_meta["ts"] = round(time.time(), 1)
                        self.map_meta["stale"] = True
                        self.map_meta["lidar_age"] = ag.get("lidar")
                        self.map_meta["pose_age"] = ag.get("pose")'''
if old not in t:
    print("MISS stale age"); sys.exit(1)
t = t.replace(old, new, 1)
io.open(P, "w", encoding="utf-8", newline="\n").write(t)
import py_compile
py_compile.compile(P, doraise=True)
print("ok   stale lidar_age refresh, compile OK")