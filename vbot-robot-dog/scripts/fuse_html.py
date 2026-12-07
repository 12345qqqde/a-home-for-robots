# -*- coding: utf-8 -*-
"""把 :8770 的实时能力融合进 :8900 大屏（前端部分）。
1) WebGL 点云支持删除（swap-remove）+ /api/gone 增量 → 旧点按时间真的消失
2) 新增「实时占用栅格」面板（按时间衰减的 2D 图，来自 :8770）
3) 新增「任务 · GPT 决策流」面板 + 找门/巡逻/停止/唤醒 控制
"""
import io, sys, re

P = r"D:\视觉抓取\inspect\index.html"
s = io.open(P, encoding="utf-8").read()
orig = s


def sub1(old, new, tag):
    global s
    if old not in s:
        print("MISS", tag)
        sys.exit(1)
    s = s.replace(old, new, 1)
    print("ok  ", tag)


# ---------- 1. CSS ----------
sub1("/* 相机 */",
     """/* —— 融合：实时占用栅格 —— */
#occ{left:18px;bottom:196px;width:330px}
#occ .obody{padding:9px 11px 10px}
#occ img{width:100%;height:212px;object-fit:contain;display:block;border-radius:9px;
  background:#070d16;border:1px solid rgba(96,168,224,.14);image-rendering:pixelated}
#occ .olg{display:flex;flex-wrap:wrap;gap:4px 10px;margin-top:7px;font-size:9.5px;color:var(--dim)}
#occ .olg i{display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:4px;vertical-align:-1px}
#occ .ometa{margin-top:6px;font-family:var(--mono);font-size:9.5px;color:var(--dim);line-height:1.6}
#occ .ometa b{color:var(--cyan);font-weight:600}
#occ .ometa b.bad{color:var(--red)}
/* —— 融合：任务决策流 —— */
#mission{left:50%;top:68px;transform:translateX(-50%);width:404px}
#mission .mbody{padding:9px 12px 11px}
#mission .mrow{display:flex;gap:8px;font-size:10px;color:var(--dim);margin-bottom:5px}
#mission .mrow b{font-family:var(--mono);color:var(--txt);font-weight:600}
#mission .mrow b.hi{color:var(--green)} #mission .mrow b.warn{color:var(--amber)}
#mission .mlog{height:132px;overflow-y:auto;font-family:var(--mono);font-size:10px;line-height:1.62;
  background:rgba(4,10,18,.6);border:1px solid rgba(96,168,224,.1);border-radius:8px;padding:6px 8px}
#mission .mlog div{margin-bottom:2px;word-break:break-all}
#mission .mlog .t{color:#4d6478;margin-right:5px}
.ev-llm{color:var(--cyan)} .ev-safety{color:var(--amber)} .ev-veto{color:var(--red)}
.ev-result{color:var(--txt)} .ev-door{color:#c084fc} .ev-nav{color:var(--green)}
.ev-explorer{color:#38bdf8} .ev-system{color:var(--dim)} .ev-plan{color:#38bdf8}
#mission .mbar{display:flex;gap:6px;margin-top:8px;flex-wrap:wrap}
#mission .mb{padding:5px 11px;border-radius:8px;font-size:10.5px;cursor:pointer;user-select:none;
  background:rgba(20,42,64,.8);border:1px solid var(--line2);color:var(--txt);letter-spacing:.06em}
#mission .mb:hover{background:rgba(32,66,98,.9);border-color:var(--cyan)}
#mission .mb.go{background:rgba(20,70,52,.85);border-color:rgba(94,242,160,.4)}
#mission .mb.stop{background:rgba(78,24,24,.85);border-color:rgba(255,93,93,.4)}
.fold{margin-left:8px;cursor:pointer;color:var(--dim);font-size:11px;letter-spacing:0}
.fold:hover{color:var(--cyan)}
.panel.folded .obody,.panel.folded .mbody{display:none}
/* 相机 */""",
     "css")

# ---------- 2. 顶栏加衰减统计 ----------
m = re.search(r'(<div class="stats">)(.*?)(</div>\s*<div class="clock")', s, re.S)
if not m:
    print("MISS header stats"); sys.exit(1)
blk = m.group(2)
add = '\n    <div><span>已衰减</span><b id="hGone">0</b></div>'
s = s[:m.end(2)] + add + s[m.end(2):]
print("ok   header stat")

# ---------- 3. 面板 HTML ----------
sub1('<div class="panel" id="legend">',
     """<div class="panel" id="occ">
  <div class="cap"><i></i>实时占用栅格 · 按时间衰减<em id="occT">--</em><span class="fold" data-fold="occ">▾</span></div>
  <div class="obody">
    <img id="occImg" alt="occupancy"/>
    <div class="olg">
      <span><i style="background:#ff2828"></i>当前帧</span>
      <span><i style="background:#111"></i>静态墙</span>
      <span><i style="background:#f08c1e"></i>动态·约4s退净</span>
      <span><i style="background:#f2f2f2"></i>空闲</span>
      <span><i style="background:#6e6e6e"></i>未知</span>
    </div>
    <div class="ometa" id="occMeta">等待建图…</div>
  </div>
</div>

<div class="panel" id="mission">
  <div class="cap"><i></i>任务 · GPT 决策流<em id="mState">idle</em><span class="fold" data-fold="mission">▾</span></div>
  <div class="mbody">
    <div class="mrow"><span>步数</span><b id="mStep">0</b><span>位移</span><b id="mDisp">--</b>
      <span>GPT</span><b id="mGpt">0</b><span>目标</span><b id="mGoal">--</b></div>
    <div class="mrow"><span>净空方向</span><b id="mGap">--</b><span>数据龄</span><b id="mAge">--</b></div>
    <div class="mlog" id="mLog"><div>等待任务…</div></div>
    <div class="mbar">
      <div class="mb go" id="mbDoor">找门</div>
      <div class="mb go" id="mbPatrol">巡逻</div>
      <div class="mb stop" id="mbStop">停止</div>
      <div class="mb" id="mbWake">唤醒站立</div>
      <div class="mb" id="mbClearOcc">清空地图</div>
    </div>
  </div>
</div>

<div class="panel" id="legend">""",
     "panels html")

# ---------- 4. 点云 slot 索引 ----------
sub1("let nPts = 0;",
     """let nPts = 0;
// —— 融合：体素槽位索引，支持按时间删点（swap-remove）——
let slotOf = new Map();
const vkey = (x, y, z) => x.toFixed(4) + "|" + y.toFixed(4) + "|" + z.toFixed(4);
let goneSeq = 0, nGone = 0;
function uploadCloud() {
  gl.bindBuffer(gl.ARRAY_BUFFER, posBuf); gl.bufferSubData(gl.ARRAY_BUFFER, 0, posArr.subarray(0, nPts * 3));
  gl.bindBuffer(gl.ARRAY_BUFFER, colBuf); gl.bufferSubData(gl.ARRAY_BUFFER, 0, colArr.subarray(0, nPts * 3));
}
function dropSlot(i) {
  const last = nPts - 1;
  if (i < 0 || i > last) return;
  const lk = vkey(posArr[last * 3], posArr[last * 3 + 1], posArr[last * 3 + 2]);
  if (i !== last) {
    for (let c = 0; c < 3; c++) {
      posArr[i * 3 + c] = posArr[last * 3 + c];
      colArr[i * 3 + c] = colArr[last * 3 + c];
    }
    slotOf.set(lk, i);
  }
  slotOf.delete(vkey(posArr[last * 3], posArr[last * 3 + 1], posArr[last * 3 + 2]));
  nPts = last;
}""",
     "slot index")

# ---------- 5. pollCloud 记槽位 ----------
sub1("""    if (full) nPts = 0;
    const add = Math.min(cnt, MAX_PTS - nPts);
    const base = 16;
    for (let i = 0; i < add; i++) {
      const o = base + i * 16, j = (nPts + i) * 3;
      posArr[j] = dv.getFloat32(o, true); posArr[j + 1] = dv.getFloat32(o + 4, true); posArr[j + 2] = dv.getFloat32(o + 8, true);
      colArr[j] = dv.getUint8(o + 12); colArr[j + 1] = dv.getUint8(o + 13); colArr[j + 2] = dv.getUint8(o + 14);
    }
    nPts += add;""",
     """    if (full) { nPts = 0; slotOf.clear(); }
    const add = Math.min(cnt, MAX_PTS - nPts);
    const base = 16;
    for (let i = 0; i < add; i++) {
      const o = base + i * 16, j = (nPts + i) * 3;
      const x = dv.getFloat32(o, true), y = dv.getFloat32(o + 4, true), z = dv.getFloat32(o + 8, true);
      posArr[j] = x; posArr[j + 1] = y; posArr[j + 2] = z;
      colArr[j] = dv.getUint8(o + 12); colArr[j + 1] = dv.getUint8(o + 13); colArr[j + 2] = dv.getUint8(o + 14);
      slotOf.set(vkey(x, y, z), nPts + i);
    }
    nPts += add;""",
     "pollCloud slots")

# ---------- 6. pollGone ----------
sub1("function bindCam() {",
     """// —— 融合：按时间删点。服务端 TTL 到点就发删除增量，这里真的把点从 GPU 缓冲里挪走 ——
async function pollGone() {
  try {
    const r = await fetch("/api/gone?since=" + goneSeq, { cache: "no-store" });
    const buf = await r.arrayBuffer();
    if (buf.byteLength < 16) return;
    const dv = new DataView(buf);
    const gs = dv.getUint32(4, true), cnt = dv.getUint32(8, true), full = dv.getUint8(12) === 1;
    if (full) {           // 落后太多：整层重取
      nPts = 0; slotOf.clear(); S.seq = 0; goneSeq = gs; uploadCloud(); return;
    }
    if (!cnt) { goneSeq = gs; return; }
    let removed = 0;
    for (let i = 0; i < cnt; i++) {
      const o = 16 + i * 12;
      const k = vkey(dv.getFloat32(o, true), dv.getFloat32(o + 4, true), dv.getFloat32(o + 8, true));
      const idx = slotOf.get(k);
      if (idx !== undefined) { dropSlot(idx); removed++; }
    }
    if (removed) { uploadCloud(); nGone += removed; }
    goneSeq = gs;
  } catch (e) { /* 下一拍再试 */ }
}

function bindCam() {""",
     "pollGone")

# ---------- 7. 清空按钮同步 ----------
sub1('  nPts = 0; S.seq = 0; toast("点云已清空");',
     '  nPts = 0; S.seq = 0; slotOf.clear(); goneSeq = 0; nGone = 0; uploadCloud(); toast("点云已清空");',
     "clear button")

# ---------- 8. snapshot 显示衰减 ----------
sub1('    $("hFps").textContent = (st.fps || 0).toFixed(1);',
     '    $("hFps").textContent = (st.fps || 0).toFixed(1);\n'
     '    if ($("hGone")) $("hGone").textContent = ((st.decayed || 0)).toLocaleString();',
     "gone stat")

# ---------- 9. 融合面板的 JS ----------
sub1("setInterval(pollGpt, 1000);",
     """setInterval(pollGpt, 1000);

/* ================= 融合：:8770 任务层 ================= */
const MI = "/api/mission";
let occTs = 0, mLogSeen = 0;
function mEsc(v){ return String(v==null?"":v).replace(/&/g,"&amp;").replace(/</g,"&lt;"); }

async function pollOccMeta(){
  try{
    const r = await fetch(MI+"/mapmeta",{cache:"no-store"});
    if(!r.ok) return;
    const m = await r.json();
    const stale = !!m.stale;
    const age = m.lidar_age==null ? null : m.lidar_age;
    $("occT").textContent = stale ? "数据过期" : "LIVE";
    $("occMeta").innerHTML =
      `静态 <b>${m.static_cells??0}</b> · 动态 <b>${m.dynamic_cells??0}</b> · 已淡出 <b>${m.faded_total??0}</b><br>`+
      `已探索 <b>${m.known_cells??0}</b> 格 · 雷达龄 <b class="${(age!=null&&age>1)?'bad':''}">${age==null?'--':age.toFixed(2)+'s'}</b>`;
    if(m.ts && m.ts!==occTs){ occTs=m.ts; refreshOcc(); }
  }catch(e){ $("occT").textContent="离线"; }
}
function refreshOcc(){
  const im = new Image();
  im.onload = ()=>{ $("occImg").src = im.src; };
  im.src = MI+"/map?t="+Date.now();
}

const WHO = {llm:"GPT",safety:"安全",veto:"否决",result:"执行",door:"门",
  nav:"本地导航",explorer:"换区域",system:"系统",plan:"计划",step:"步"};
async function pollMission(){
  try{
    const r = await fetch(MI+"/patrol",{cache:"no-store"});
    if(!r.ok) return;
    const j = await r.json();
    $("mState").textContent = j.state||"idle";
    $("mStep").textContent = j.step??0;
    $("mDisp").textContent = j.displacement||"--";
    const nv = j.nav||{};
    $("mGpt").textContent = (j.gpt_calls??0)+" 次";
    $("mGoal").textContent = nv.goal ? `[${nv.goal[0].toFixed(1)}, ${nv.goal[1].toFixed(1)}]` : "--";
    const gp = nv.gap;
    $("mGap").textContent = gp ? `${(gp.angle*180/Math.PI).toFixed(0)}° / ${gp.depth.toFixed(2)}m` : "--";
    const ag = j.data_age||{};
    const la = ag.lidar;
    $("mAge").textContent = la==null?"--":la.toFixed(2)+"s";
    $("mAge").className = (la!=null&&la>1)?"warn":"";
    const log = j.log||[];
    if(log.length!==mLogSeen){
      mLogSeen = log.length;
      const tail = log.slice(-40);
      $("mLog").innerHTML = tail.map(e=>{
        const role = e.role||"system";
        const t = e.t? new Date(e.t*1000).toLocaleTimeString("zh-CN",{hour12:false}) : "";
        return `<div class="ev-${role}"><span class="t">${t}</span>[${WHO[role]||role}] ${mEsc(e.content||e.why||"")}</div>`;
      }).join("");
      $("mLog").scrollTop = $("mLog").scrollHeight;
    }
  }catch(e){ $("mState").textContent="离线"; }
}
async function mPost(path, body){
  try{
    const r = await fetch(MI+path,{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify(body||{})});
    const j = await r.json().catch(()=>({}));
    toast(j.ok===false ? ("失败："+(j.error||"")) : "已下发");
    mLogSeen = -1;
  }catch(e){ toast("下发失败："+e); }
}
$("mbDoor").onclick   = ()=>mPost("/patrol/start",{mode:"door",max_steps:30,vision:true});
$("mbPatrol").onclick = ()=>mPost("/patrol/start",{mode:"patrol",max_steps:30,vision:true});
$("mbStop").onclick   = ()=>mPost("/patrol/stop",{});
$("mbWake").onclick   = ()=>mPost("/wake",{});
$("mbClearOcc").onclick = ()=>mPost("/map/reset",{});
document.querySelectorAll(".fold").forEach(el=>{
  el.onclick = ()=>{
    const p = $(el.dataset.fold);
    p.classList.toggle("folded");
    el.textContent = p.classList.contains("folded") ? "▸" : "▾";
  };
});
setInterval(pollOccMeta, 700);
setInterval(pollMission, 600);
setInterval(pollGone, 400);""",
     "mission js")

io.open(P, "w", encoding="utf-8", newline="\n").write(s)
print("\nWROTE %d -> %d chars" % (len(orig), len(s)))
for tag in ("pollGone", "slotOf", "id=\"occ\"", "id=\"mission\"", "/api/mission", "dropSlot"):
    print("  contains %-16s %s" % (tag, tag in s))