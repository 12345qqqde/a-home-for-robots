# -*- coding: utf-8 -*-
"""修前端遮挡：我加的 occ / mission 面板用绝对定位，压住了原有的相机画面和 3D 视图。
1366x768 实测：occ(y=252..572) 盖住 imgD(y=251..481) 70131px²，stats 盖住 gpt 17700px²，
中央 40% 区域被遮挡 53%。改成左右两条可滚动竖排导轨，任何视口都不会互相压。"""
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


# ---- 1. 导轨 CSS：插到 #occ 规则之前 ----
sub1("#occ{left:18px;bottom:196px;width:330px}",
     """/* ===== 左右导轨：所有面板竖排，永不互相遮挡，超出就滚动 ===== */
.rail{position:fixed;top:64px;bottom:80px;width:312px;z-index:4;
  display:flex;flex-direction:column;gap:8px;
  overflow-y:auto;overflow-x:hidden;padding:0 3px 4px 0;
  scrollbar-width:thin;scrollbar-color:rgba(96,168,224,.35) transparent}
.rail::-webkit-scrollbar{width:5px}
.rail::-webkit-scrollbar-thumb{background:rgba(96,168,224,.35);border-radius:3px}
.rail.left{left:14px}
.rail.right{right:14px}
.rail>.panel{position:static!important;left:auto!important;right:auto!important;
  top:auto!important;bottom:auto!important;transform:none!important;
  width:100%!important;flex:0 0 auto;margin:0!important}
@media (max-width:1180px){ .rail{width:268px} }
@media (max-height:720px){ .rail{top:58px;bottom:72px} }
#occ{width:330px}""",
     "rail css")

# ---- 2. 面板瘦身，让一屏能装下更多 ----
sub1("#occ img{width:100%;height:212px;", "#occ img{width:100%;height:170px;", "occ img height")
sub1("#mission{left:50%;top:68px;transform:translateX(-50%);width:404px}",
     "#mission{width:100%}", "mission position")
sub1("#mission .mlog{height:132px;", "#mission .mlog{height:112px;", "mission log height")
sub1("#mini{right:18px;bottom:88px;width:236px;height:178px;padding:7px}",
     "#mini{width:100%;height:168px;padding:7px}", "mini position")
sub1("#gpt{right:18px;bottom:284px;width:300px}", "#gpt{width:100%}", "gpt position")
sub1("#qtm{right:340px;bottom:88px;width:300px}", "#qtm{width:100%}", "qtm position")
sub1("#stats{right:18px;top:68px;width:300px}", "#stats{width:100%}", "stats position")
sub1("#cams{left:18px;top:68px;width:330px}", "#cams{width:100%}", "cams position")
sub1("#legend{left:18px;bottom:92px;padding:9px 12px;",
     "#legend{padding:9px 12px;", "legend position")

# ---- 3. 运行时把面板搬进导轨（不改原 HTML 结构，避免动到事件绑定）----
sub1("bindCam(); pipeline();",
     """/* 把面板收进左右导轨：左=相机/占用栅格/图例，右=状态/GPT/任务/小地图/量子。
   用 appendChild 搬移，元素本身和它的事件监听都保留。 */
(function rails(){
  const mk = (id, side) => {
    const d = document.createElement("div");
    d.className = "rail " + side; d.id = id;
    document.body.appendChild(d); return d;
  };
  const L = mk("railL", "left"), R = mk("railR", "right");
  ["cams","occ","legend"].forEach(id => {
    const e = document.getElementById(id); if (e) L.appendChild(e);
  });
  ["stats","gpt","mission","mini","qtm"].forEach(id => {
    const e = document.getElementById(id); if (e) R.appendChild(e);
  });
  // 视口矮的时候默认折叠次要面板，保证相机和 3D 一眼可见
  if (innerHeight < 820) {
    ["qtm","mission"].forEach(id => {
      const e = document.getElementById(id); if (e) e.classList.add("folded");
    });
  }
})();
bindCam(); pipeline();""",
     "rails runtime")

io.open(H, "w", encoding="utf-8", newline="\n").write(s)
print("\nHTML %d -> %d" % (n0, len(s)))