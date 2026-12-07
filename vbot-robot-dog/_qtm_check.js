
"use strict";
/* ================= 基础 ================= */
const $ = (id) => document.getElementById(id);
// 图像走 :8901，和轮询分开连接池
const IMG_BASE = location.protocol + "//" + location.hostname + ":" +
                 ((parseInt(location.port || "8900", 10) || 8900) + 1);
const MAX_PTS = 260000;
const canvas = $("gl");
const gl = canvas.getContext("webgl", { antialias: true, alpha: false });
if (!gl) { $("err").textContent = "此浏览器不支持 WebGL"; }

/* ---------- 数学 ---------- */
function perspective(fovy, aspect, near, far) {
  const f = 1 / Math.tan(fovy / 2), nf = 1 / (near - far);
  return new Float32Array([f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) * nf, -1, 0, 0, 2 * far * near * nf, 0]);
}
function lookAt(eye, ctr, up) {
  const z = norm(sub(eye, ctr)), x = norm(cross(up, z)), y = cross(z, x);
  return new Float32Array([x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0,
    -dot(x, eye), -dot(y, eye), -dot(z, eye), 1]);
}
function mul(a, b) {
  const o = new Float32Array(16);
  for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) {
    let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + j] * b[i * 4 + k];
    o[i * 4 + j] = s;
  }
  return o;
}
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a) => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };

/* ---------- 着色器 ---------- */
const VS_POINT = `
attribute vec3 aPos; attribute vec3 aCol;
uniform mat4 uVP; uniform float uScale;
varying vec3 vCol; varying float vD;
void main(){
  vec4 p = uVP * vec4(aPos,1.0);
  gl_Position = p;
  float d = max(0.001, -p.z);
  gl_PointSize = clamp(uScale / d, 1.3, 7.5);
  vCol = aCol;
  vD = d;
}`;
const FS_POINT = `
precision mediump float; varying vec3 vCol; varying float vD;
void main(){
  vec2 q = gl_PointCoord - vec2(0.5);
  float r = dot(q,q);
  if (r > 0.25) discard;
  float a = (1.0 - r*2.4) * clamp(1.35 - vD*0.035, 0.22, 1.0);
  gl_FragColor = vec4(vCol * (1.0 - r*1.1), a);
}`;
const VS_LINE = `
attribute vec3 aPos; attribute vec3 aCol;
uniform mat4 uVP; varying vec3 vC;
void main(){ gl_Position = uVP*vec4(aPos,1.0); vC = aCol; }`;
const FS_LINE = `
precision mediump float; varying vec3 vC;
void main(){ gl_FragColor = vec4(vC, 0.9); }`;

window.__shaderLog = [];
function shader(type, src, tag) {
  const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) window.__shaderLog.push(tag + ":" + gl.getShaderInfoLog(s));
  return s;
}
function program(vs, fs, tag) {
  const p = gl.createProgram();
  gl.attachShader(p, shader(gl.VERTEX_SHADER, vs, tag + ".vs")); gl.attachShader(p, shader(gl.FRAGMENT_SHADER, fs, tag + ".fs"));
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) window.__shaderLog.push(tag + ".link:" + gl.getProgramInfoLog(p));
  return p;
}
const progP = program(VS_POINT, FS_POINT, "point");
const progL = program(VS_LINE, FS_LINE, "line");
const locP = { aPos: gl.getAttribLocation(progP, "aPos"), aCol: gl.getAttribLocation(progP, "aCol"), uVP: gl.getUniformLocation(progP, "uVP"), uScale: gl.getUniformLocation(progP, "uScale") };
const locL = { aPos: gl.getAttribLocation(progL, "aPos"), aCol: gl.getAttribLocation(progL, "aCol"), uVP: gl.getUniformLocation(progL, "uVP") };
window.__progs = { pLink: gl.getProgramParameter(progP, gl.LINK_STATUS), lLink: gl.getProgramParameter(progL, gl.LINK_STATUS), locP, locL };

/* ---------- 点云缓冲 ---------- */
const posBuf = gl.createBuffer();
const colBuf = gl.createBuffer();
let posArr = new Float32Array(MAX_PTS * 3);
let colArr = new Uint8Array(MAX_PTS * 3);
let nPts = 0;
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
}
gl.bindBuffer(gl.ARRAY_BUFFER, posBuf); gl.bufferData(gl.ARRAY_BUFFER, posArr.byteLength, gl.DYNAMIC_DRAW);
gl.bindBuffer(gl.ARRAY_BUFFER, colBuf); gl.bufferData(gl.ARRAY_BUFFER, colArr.byteLength, gl.DYNAMIC_DRAW);

/* ---------- 线段：网格 / 狗 / 轨迹 ---------- */
function gridLines() {
  const MN = [], MC = [], L = 32;
  const minor = [0.10, 0.22, 0.30], major = [0.22, 0.46, 0.60];
  for (let i = -L; i <= L; i++) {
    const c = (i % 5 === 0) ? major : minor;
    const a = [i, -L, 0], b = [i, L, 0], d = [-L, i, 0], e = [L, i, 0];
    MN.push(...a, ...b, ...d, ...e);
    for (let k = 0; k < 4; k++) MC.push(...c);
  }
  return { pos: new Float32Array(MN), col: new Uint8Array(MC.map((v) => Math.round(v * 255))) };
}
const G = gridLines();
const gridPosBuf = gl.createBuffer(), gridColBuf = gl.createBuffer();
gl.bindBuffer(gl.ARRAY_BUFFER, gridPosBuf); gl.bufferData(gl.ARRAY_BUFFER, G.pos, gl.STATIC_DRAW);
gl.bindBuffer(gl.ARRAY_BUFFER, gridColBuf); gl.bufferData(gl.ARRAY_BUFFER, G.col, gl.STATIC_DRAW);

const dynPosBuf = gl.createBuffer(), dynColBuf = gl.createBuffer();
let dynPos = new Float32Array(0), dynCol = new Uint8Array(0);
const C = {
  dog: [0.20, 0.92, 0.86], dogDark: [0.07, 0.44, 0.46],
  arrow: [1.0, 0.72, 0.30], trail: [0.35, 0.72, 0.95],
};

/* ================= 状态 ================= */
const S = {
  pose: null, posture: "?", soc: null, seq: 0, target: [0, 0, 0.1],
  yaw: -0.9, pitch: -0.55, dist: 7.5, autoOrbit: false, follow: true,
  trail: [], points: 0, yawPct: 0, err: "", fps: 0, distTravelled: 0,
};
const ringCtx = $("ring").getContext("2d");
const mini = $("minimap").getContext("2d");

/* ================= 数据轮询 ================= */
async function pollState() {
  try {
    const r = await fetch("/api/state", { cache: "no-store" });
    const st = await r.json();
    S.pose = st.pose; S.posture = st.posture; S.soc = st.soc;
    S.points = st.points; S.yawPct = st.yaw_pct; S.trail = st.trail || [];
    const p = st.pose || {};
    S.target = [p.x || 0, p.y || 0, 0.15];
    $("hPts").textContent = (st.points || 0).toLocaleString();
    $("hFps").textContent = (st.fps || 0).toFixed(1);
    if ($("hGone")) $("hGone").textContent = ((st.decayed || 0)).toLocaleString();
    if ($("lgLive")) $("lgLive").textContent =
      `实时：存活 ${(st.points||0).toLocaleString()} · 已删 ${(st.decayed||0).toLocaleString()}`
      + ` · 静态 ${(st.static_pts||0).toLocaleString()} · TTL ${st.ttl_dyn||6}s`;
    $("hLat").textContent = (st.latency_ms || 0).toFixed(0) + " ms";
    $("hLat").className = (st.latency_ms || 0) > 800 ? "warn" : "";
    $("sPosture").textContent = (st.posture === "STANDING" ? "STANDING · 站立" : st.posture === "LYING" ? "LYING · 趴下" : st.posture || "?");
    $("sSoc").textContent = st.soc == null ? "--" : st.soc.toFixed(0) + " %";
    $("sSoc").className = st.soc != null && st.soc < 25 ? "bad" : st.soc != null && st.soc < 40 ? "warn" : "hi";
    $("sPose").textContent = p.x == null ? "--" : `${p.x.toFixed(2)} / ${p.y.toFixed(2)} m`;
    $("sYawDeg").textContent = p.yaw == null ? "--" : ((p.yaw * 180 / Math.PI) % 360).toFixed(0) + "°";
    // 里程
    const t = S.trail; let dsum = 0;
    for (let i = 1; i < t.length; i++) dsum += Math.hypot(t[i][0] - t[i - 1][0], t[i][1] - t[i - 1][1]);
    S.distTravelled = dsum;
    $("sDist").textContent = dsum.toFixed(1) + " m";
    $("sCov").textContent = (st.yaw_pct || 0).toFixed(0) + "%";
    $("sCovTip").textContent = (st.yaw_pct || 0) >= 90 ? "覆盖良好" : (st.yaw_pct || 0) >= 45 ? "继续环视" : "扫描中…";
    drawRing(st.yaw_pct || 0);
    $("live").classList.toggle("off", !(st.latency_ms >= 0 && st.latency_ms < 2500));
    S.err = (st.errors || []).join("\n");
    $("err").textContent = S.err;
  } catch (e) { $("live").classList.add("off"); }
}

window.__cloudDiag = "init";
async function pollCloud() {
  try {
    const r = await fetch("/api/cloud?since=" + S.seq, { cache: "no-store" });
    const buf = await r.arrayBuffer();
    window.__cloudDiag = "bytes=" + buf.byteLength + " status=" + r.status;
    if (buf.byteLength < 16) return;
    const dv = new DataView(buf);
    const seq = dv.getUint32(4, true), cnt = dv.getUint32(8, true), full = dv.getUint8(12) === 1;
    if (!cnt) { S.seq = seq; return; }
    if (full) { nPts = 0; slotOf.clear(); }
    const add = Math.min(cnt, MAX_PTS - nPts);
    const base = 16;
    for (let i = 0; i < add; i++) {
      const o = base + i * 16, j = (nPts + i) * 3;
      const x = dv.getFloat32(o, true), y = dv.getFloat32(o + 4, true), z = dv.getFloat32(o + 8, true);
      posArr[j] = x; posArr[j + 1] = y; posArr[j + 2] = z;
      colArr[j] = dv.getUint8(o + 12); colArr[j + 1] = dv.getUint8(o + 13); colArr[j + 2] = dv.getUint8(o + 14);
      slotOf.set(vkey(x, y, z), nPts + i);
    }
    nPts += add;
    gl.bindBuffer(gl.ARRAY_BUFFER, posBuf); gl.bufferSubData(gl.ARRAY_BUFFER, 0, posArr.subarray(0, nPts * 3));
    gl.bindBuffer(gl.ARRAY_BUFFER, colBuf); gl.bufferSubData(gl.ARRAY_BUFFER, 0, colArr.subarray(0, nPts * 3));
    S.seq = seq;
    if (cnt > add) toast("点云已达上限，请清空后继续");
  } catch (e) { window.__cloudDiag = "ERR " + e; }
}

// —— 融合：按时间删点。服务端 TTL 到点就发删除增量，这里真的把点从 GPU 缓冲里挪走 ——
let pollGoneBusy = false;
async function pollGone(){
  if (pollGoneBusy) return; pollGoneBusy = true;
  try { await pollGoneInner(); } finally { pollGoneBusy = false; }
}
async function pollGoneInner(){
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

function bindCam() {
  const snap = location.search.indexOf("snap") >= 0;
  const t = Date.now();
  if (snap) {
    $("imgL").src = IMG_BASE + "/api/left.jpg?t=" + t;
    $("imgR").src = IMG_BASE + "/api/right.jpg?t=" + t;
    $("imgD").src = IMG_BASE + "/api/depth.png?t=" + t;
    $("tD").textContent = "快照";
  } else {
    $("imgL").src = IMG_BASE + "/api/left.mjpg?t=" + t;
    $("imgR").src = IMG_BASE + "/api/right.mjpg?t=" + t;
    $("imgD").src = IMG_BASE + "/api/depth.mjpg?t=" + t;
    $("tD").textContent = "实时 MJPEG";
  }
  setInterval(() => { $("camT").textContent = new Date().toLocaleTimeString("zh-CN", { hour12: false }); }, 1000);
}
$("imgL").addEventListener("error", () => { $("camT").textContent = "无图像"; });

/* ================= 渲染 ================= */
function pushV(ax, ay, az, bx, by, bz, c) {
  dynPos.push(ax, ay, az, bx, by, bz);
  dynCol.push(c[0] * 255, c[1] * 255, c[2] * 255, c[0] * 255, c[1] * 255, c[2] * 255);
}

function rebuildDyn() {
  dynPos = []; dynCol = [];
  const p = S.pose;
  if (p) {
    const x = p.x, y = p.y, z = 0.02, yaw = p.yaw || 0, c = Math.cos(yaw), s = Math.sin(yaw);
    const P = (fx, fy, fz) => [x + fx * c - fy * s, y + fx * s + fy * c, z + fz];
    const w = 0.26, l = 0.50, h = 0.30;
    // 地面矩形 + 竖柱（线框）
    const base = [P(-l, -w, 0), P(l, -w, 0), P(l, w, 0), P(-l, w, 0)];
    for (let i = 0; i < 4; i++) { const a = base[i], b = base[(i + 1) % 4]; pushV(a[0], a[1], a[2], b[0], b[1], b[2], C.dog); }
    const top = [P(-l, -w, h), P(l, -w, h), P(l, w, h), P(-l, w, h)];
    for (let i = 0; i < 4; i++) { const a = top[i], b = top[(i + 1) % 4]; pushV(a[0], a[1], a[2], b[0], b[1], b[2], C.dog); }
    for (let i = 0; i < 4; i++) pushV(base[i][0], base[i][1], base[i][2], top[i][0], top[i][1], top[i][2], C.dogDark);
    // 朝向箭头（粗三角）
    const tip = P(l + 0.55, 0, 0.18), bl = P(l + 0.20, -0.18, 0.18), br = P(l + 0.20, 0.18, 0.18);
    pushV(bl[0], bl[1], bl[2], tip[0], tip[1], tip[2], C.arrow);
    pushV(br[0], br[1], br[2], tip[0], tip[1], tip[2], C.arrow);
    // 地面光斑（十字）
    const r = 0.9;
    pushV(x - r, y, 0.012, x + r, y, 0.012, [0.05, 0.3, 0.32]);
    pushV(x, y - r, 0.012, x, y + r, 0.012, [0.05, 0.3, 0.32]);
  }
  // —— 世界坐标轴：X 红 / Y 绿 / Z 蓝，每 1m 一个刻度 ——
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
  const t = S.trail || [];
  for (let i = 1; i < t.length; i++) {
    const a = t[i - 1], b = t[i];
    const k = i / Math.max(1, t.length - 1);
    pushV(a[0], a[1], 0.02, b[0], b[1], 0.02, [0.10 + 0.15 * k, 0.40 + 0.30 * k, 0.52 + 0.28 * k]);
  }
  const pos = new Float32Array(dynPos), col = new Uint8Array(dynCol);
  gl.bindBuffer(gl.ARRAY_BUFFER, dynPosBuf); gl.bufferData(gl.ARRAY_BUFFER, pos, gl.DYNAMIC_DRAW);
  gl.bindBuffer(gl.ARRAY_BUFFER, dynColBuf); gl.bufferData(gl.ARRAY_BUFFER, col, gl.DYNAMIC_DRAW);
}

function resize() {
  const dpr = Math.min(devicePixelRatio || 1, 2);
  canvas.width = innerWidth * dpr; canvas.height = innerHeight * dpr;
  gl.viewport(0, 0, canvas.width, canvas.height);
}
addEventListener("resize", resize); resize();

window.__glLog = [];
function chk(tag) { const e = gl.getError(); if (e !== gl.NO_ERROR) { window.__glLog.push(tag + ":" + e); if (window.__glLog.length > 8) window.__glLog.shift(); } }

let lastT = 0, fpsAcc = 0, fpsCnt = 0, lastDyn = 0;
function frame(t) {
  const dt = lastT ? (t - lastT) / 1000 : 0.016; lastT = t;
  fpsAcc += dt; fpsCnt++;
  if (fpsAcc > 0.5) { S.fps = fpsCnt / fpsAcc; fpsAcc = 0; fpsCnt = 0; }
  if (S.autoOrbit) S.yaw += dt * 0.22;
  if (t - lastDyn > 300) { lastDyn = t; rebuildDyn(); }
  const asp = canvas.width / canvas.height;
  const proj = perspective(52 * Math.PI / 180, asp, 0.05, 130);
  const tgt = S.follow && S.pose ? S.target : [0, 0, 0.6];
  const el = -S.pitch, az = S.yaw;
  const eye = [tgt[0] + S.dist * Math.cos(el) * Math.cos(az),
               tgt[1] + S.dist * Math.cos(el) * Math.sin(az),
               tgt[2] + S.dist * Math.sin(el)];
  const view = lookAt(eye, tgt, [0, 0, 1]);
  const vp = mul(proj, view);

  gl.clearColor(0.012, 0.024, 0.045, 1);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL);
  gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

  // 网格
  gl.useProgram(progL);
  gl.disableVertexAttribArray(locP.aCol); gl.disableVertexAttribArray(locP.aPos);
  gl.enableVertexAttribArray(locL.aPos); gl.enableVertexAttribArray(locL.aCol);
  gl.uniformMatrix4fv(locL.uVP, false, vp);
  gl.bindBuffer(gl.ARRAY_BUFFER, gridPosBuf);
  gl.vertexAttribPointer(locL.aPos, 3, gl.FLOAT, false, 0, 0);
  gl.bindBuffer(gl.ARRAY_BUFFER, gridColBuf);
  gl.vertexAttribPointer(locL.aCol, 3, gl.UNSIGNED_BYTE, true, 0, 0);
  gl.drawArrays(gl.LINES, 0, G.pos.length / 3); chk("grid");

  // 狗 + 轨迹
  if (dynPos.length >= 6) {
    gl.bindBuffer(gl.ARRAY_BUFFER, dynPosBuf);
    gl.vertexAttribPointer(locL.aPos, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, dynColBuf);
    gl.vertexAttribPointer(locL.aCol, 3, gl.UNSIGNED_BYTE, true, 0, 0);
    gl.drawArrays(gl.LINES, 0, dynPos.length / 3); chk("dyn");
  }

  // 点云
  if (nPts > 0) {
    gl.useProgram(progP);
    gl.enableVertexAttribArray(locP.aPos); gl.enableVertexAttribArray(locP.aCol);
    gl.uniformMatrix4fv(locP.uVP, false, vp);
    gl.uniform1f(locP.uScale, 170 * Math.min(devicePixelRatio || 1, 2));
    gl.bindBuffer(gl.ARRAY_BUFFER, posBuf);
    gl.vertexAttribPointer(locP.aPos, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, colBuf);
    gl.vertexAttribPointer(locP.aCol, 3, gl.UNSIGNED_BYTE, true, 0, 0);
    gl.drawArrays(gl.POINTS, 0, nPts); chk("points");
  }
  updateDogTag(vp);
  drawMini();
  requestAnimationFrame(frame);
}

function updateDogTag(vp) {
  const tag = $("dogTag");
  if (!S.pose || !S.pose.x) { tag.style.display = "none"; return; }
  const x = S.pose.x, y = S.pose.y, z = 0.55;
  const cx = vp[0] * x + vp[4] * y + vp[8] * z + vp[12];
  const cy = vp[1] * x + vp[5] * y + vp[9] * z + vp[13];
  const cw = vp[3] * x + vp[7] * y + vp[11] * z + vp[15];
  if (cw <= 0) { tag.style.display = "none"; return; }
  const sx = (cx / cw * 0.5 + 0.5) * innerWidth, sy = (1 - (cy / cw * 0.5 + 0.5)) * innerHeight;
  if (sx < -50 || sx > innerWidth + 50 || sy < -20 || sy > innerHeight + 20) { tag.style.display = "none"; return; }
  tag.style.display = "block";
  tag.style.left = sx + "px"; tag.style.top = (sy - 8) + "px";
  tag.textContent = S.posture === "STANDING" ? "VBOT · 站立" : S.posture === "LYING" ? "VBOT · 趴下" : "VBOT";
}

/* ---------- 覆盖环 ---------- */
function drawRing(pct) {
  const w = 148, h = 148, cx = w / 2, cy = h / 2, R = 62;
  ringCtx.clearRect(0, 0, w, h);
  ringCtx.lineWidth = 12; ringCtx.strokeStyle = "rgba(96,168,224,.13)";
  ringCtx.beginPath(); ringCtx.arc(cx, cy, R, 0, Math.PI * 2); ringCtx.stroke();
  const g = ringCtx.createLinearGradient(0, 0, w, h);
  g.addColorStop(0, "#2ee6d6"); g.addColorStop(1, "#4aa8ff");
  ringCtx.strokeStyle = g; ringCtx.lineCap = "round";
  ringCtx.beginPath(); ringCtx.arc(cx, cy, R, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * Math.min(1, pct / 100)); ringCtx.stroke();
  ringCtx.fillStyle = "rgba(126,151,173,.85)"; ringCtx.font = "600 12px Consolas,monospace";
  ringCtx.textAlign = "center"; ringCtx.fillText("12 SECTORS", cx, cy + 4);
}

/* ---------- 小地图 ---------- */
function drawMini() {
  const W = 222, H = 164;
  mini.clearRect(0, 0, W, H);
  const cx = W / 2, cy = H / 2, scale = 11;
  mini.strokeStyle = "rgba(96,168,224,.13)"; mini.lineWidth = 1;
  mini.beginPath();
  for (let i = -8; i <= 8; i++) {
    mini.moveTo(cx + i * scale, 0); mini.lineTo(cx + i * scale, H);
    mini.moveTo(0, cy + i * scale); mini.lineTo(W, cy + i * scale);
  }
  mini.stroke();
  // 点云足迹
  mini.fillStyle = "rgba(70,200,190,.5)";
  const step = Math.max(1, Math.floor(nPts / 1100));
  for (let i = 0; i < nPts; i += step) {
    const x = posArr[i * 3], y = posArr[i * 3 + 1];
    mini.fillRect(cx + x * scale, cy - y * scale, 1.3, 1.3);
  }
  // 轨迹
  const t = S.trail;
  if (t.length > 1) {
    mini.strokeStyle = "rgba(255,184,77,.55)"; mini.lineWidth = 1.3; mini.beginPath();
    t.forEach((p, i) => { const X = cx + p[0] * scale, Y = cy - p[1] * scale; i ? mini.lineTo(X, Y) : mini.moveTo(X, Y); });
    mini.stroke();
  }
  // 狗（三角 + 光晕）
  if (S.pose) {
    const X = cx + S.pose.x * scale, Y = cy - S.pose.y * scale;
    mini.save(); mini.translate(X, Y);
    const grd = mini.createRadialGradient(0, 0, 1, 0, 0, 16);
    grd.addColorStop(0, "rgba(53,230,212,.5)"); grd.addColorStop(1, "rgba(53,230,212,0)");
    mini.fillStyle = grd; mini.beginPath(); mini.arc(0, 0, 16, 0, Math.PI * 2); mini.fill();
    mini.rotate(-(S.pose.yaw || 0));
    mini.fillStyle = "#35e6d4"; mini.beginPath();
    mini.moveTo(7.5, 0); mini.lineTo(-4.5, 4.6); mini.lineTo(-4.5, -4.6); mini.closePath(); mini.fill();
    mini.restore();
  }
  mini.strokeStyle = "rgba(96,168,224,.4)"; mini.lineWidth = 1;
  mini.beginPath(); mini.moveTo(W - 40, H - 14); mini.lineTo(W - 40 + 22, H - 14); mini.stroke();
  mini.fillStyle = "rgba(126,151,173,.8)"; mini.font = "9px Consolas"; mini.textAlign = "center";
  mini.fillText("2 m", W - 29, H - 22);
}

/* ---------- 交互 ---------- */
let drag = null;
canvas.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY }; canvas.setPointerCapture(e.pointerId); });
canvas.addEventListener("pointermove", (e) => {
  if (!drag) return;
  const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
  drag = { x: e.clientX, y: e.clientY };
  S.yaw -= dx * 0.006;
  S.pitch = Math.max(-1.35, Math.min(0.15, S.pitch + dy * 0.005));
});
canvas.addEventListener("pointerup", () => drag = null);
canvas.addEventListener("wheel", (e) => {
  e.preventDefault();
  S.dist = Math.max(1.6, Math.min(30, S.dist * (1 + Math.sign(e.deltaY) * 0.12)));
}, { passive: false });
canvas.addEventListener("dblclick", () => { S.yaw = -0.9; S.pitch = -0.55; S.dist = 7.5; });

function toast(msg) { const el = $("toast"); el.textContent = msg; el.classList.add("on"); clearTimeout(el._t); el._t = setTimeout(() => el.classList.remove("on"), 2200); }

$("bFollow").onclick = () => { S.follow = !S.follow; $("bFollow").classList.toggle("on", S.follow); };
$("bOrbit").onclick = () => { S.autoOrbit = !S.autoOrbit; $("bOrbit").classList.toggle("on", S.autoOrbit); };
$("bTop").onclick = () => { S.pitch = -1.42; S.dist = 16; toast("俯视视角"); };
$("bReset").onclick = () => { S.yaw = -0.9; S.pitch = -0.55; S.dist = 7.5; toast("视角已复位"); };
$("bClear").onclick = async () => {
  try { await fetch("/api/reset", { method: "POST" }); } catch (e) {}
  nPts = 0; S.seq = 0; slotOf.clear(); goneSeq = 0; nGone = 0; uploadCloud(); toast("点云已清空");
};
$("bFull").onclick = () => { (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()).catch(() => {}); };

/* 浏览器自诊断回传（headless 校验用） */
setInterval(() => {
  try {
    fetch("/api/diag", { method: "POST", body: JSON.stringify({
      pts: nPts, seq: S.seq, glLog: (window.__glLog || []).slice(-6),
      jsErr: window.__jsErrors || [], cloud: window.__cloudDiag,
      title: document.title, camLoaded: $("imgL").naturalWidth,
      depthLoaded: $("imgD").naturalWidth, progs: window.__progs,
      shaderLog: (window.__shaderLog || []).join(" || "), fps: S.fps.toFixed(1), t: Date.now()
    })}).catch(() => {});
  } catch (e) {}
}, 1500);
/* ---------- GPT 视觉大脑卡片（percept/gpt_eyes.py :8910） ---------- */
const GPT_BASE = "http://127.0.0.1:8910";
let gptRunning = true;
function gEsc(s){ return String(s == null ? "" : s).replace(/&/g,"&amp;").replace(/</g,"&lt;"); }
function gFmtPerson(p){
  if(!p) return "--";
  if(!p.present) return "无人";
  const d = {near:"近",mid:"中",far:"远"}[p.distance] || p.distance || "";
  return (p.count || 1) + " 人" + (d ? " · " + d : "");
}
function gFmtFace(f){
  if(!f) return "未检测到";
  return "1 张 · " + f.w + "px · " + (f.centered ? "居中" : "侧边");
}
function gFmtAct(a){
  const acts = (a || []).filter(x => x && x.cmd);
  if(!acts.length) return "无动作";
  return acts.map(x => (x.ok ? "✓ " : "✗ ") + x.cmd).join("、");
}
function renderGpt(j){
  gptRunning = !!j.running;
  const last = j.last || {};
  const faces = j.faces_now || [];
  $("gPerson").textContent = faces.length ? gFmtFace(faces[0]) : "未检测到";
  let ge;
  if(last.kind === "mock") ge = "[联调] 互动确认";
  else if(last.kind === "vision") ge = last.interacting ? ("互动确认 · " + (last.action || "-")) : "未确认互动";
  else if(last.kind === "error") ge = "识别出错";
  else ge = "待机";
  $("gGesture").textContent = ge;
  $("gIntent").textContent = (last.action && last.action !== "none" ? last.action : "—") + " → " + gFmtAct(last.actions);
  $("gT").textContent = gptRunning ? ("人脸引擎 · " + (j.calls || 0) + " 次确认") : "已暂停";
  const evs = (j.events || []).slice(-6).reverse();
  $("gLog").innerHTML = evs.map(e => {
    const t = new Date((e.ts || 0) * 1000).toLocaleTimeString("zh-CN", { hour12: false });
    let s;
    if(e.kind === "vision") s = "人脸" + (e.faces || 0) + " · " + (e.interacting ? "✓互动" : "未确认") + " · " + (e.action || "-") + " → " + gFmtAct(e.actions);
    else if(e.kind === "mock") s = "[联调] " + (e.action || "-") + " → " + gFmtAct(e.actions);
    else if(e.kind === "error") s = "错误 " + (e.error || "");
    else s = (e.raw || "").slice(0, 50);
    return "<div><i>" + t + "</i> " + gEsc(s) + "</div>";
  }).join("") || "<div>等待第一张人脸…</div>";
  $("gToggle").classList.toggle("on", gptRunning);
  $("gToggle").textContent = gptRunning ? "运行中" : "已暂停";
}
async function pollGpt(){
  try {
    const r = await fetch(GPT_BASE + "/api/vision", { cache: "no-store" });
    if(!r.ok) throw new Error("http " + r.status);
    renderGpt(await r.json());
  } catch(e) { $("gT").textContent = "未连接"; }
}
$("gToggle").onclick = async () => {
  try {
    await fetch(GPT_BASE + "/api/control", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: gptRunning ? "stop" : "start" }) });
    toast(gptRunning ? "GPT 视觉已暂停" : "GPT 视觉已启动");
    pollGpt();
  } catch(e) { toast("GPT 服务未连接"); }
};
$("gLook").onclick = async () => {
  try { await fetch(GPT_BASE + "/api/trigger", { method: "POST", body: "{}" }); toast("已让它看一帧"); pollGpt(); }
  catch(e) { toast("GPT 服务未连接"); }
};
setInterval(pollGpt, 1000);

/* ---------- 量子算力 · Metis 卡片（percept/quantum_api.py :8911） ---------- */
const QTM_BASE = "http://127.0.0.1:8911";
let qtmData = null, qtmBusy = false;
function qOrder(o){ return (o || []).map(i => String.fromCharCode(65 + i)).join("→"); }
function drawQRoute(){
  const cv = $("qCanvas"); if(!cv || !qtmData) return;
  const g = cv.getContext("2d"), W = cv.width, H = cv.height;
  g.clearRect(0, 0, W, H);
  const pts = (qtmData.tsp && qtmData.tsp.points) || [];
  if(pts.length < 2) return;
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const pad = 34, sx = (W - pad * 2) / Math.max(x1 - x0, 1e-6), sy = (H - pad * 2) / Math.max(y1 - y0, 1e-6);
  const s = Math.min(sx, sy);
  const ox = (W - (x1 - x0) * s) / 2, oy = (H - (y1 - y0) * s) / 2;
  const P = pts.map(p => [ox + (p[0] - x0) * s, H - (oy + (p[1] - y0) * s)]);
  const line = (order, color, dash, width) => {
    if(!order || order.length < 2) return;
    g.save(); g.setLineDash(dash); g.strokeStyle = color; g.lineWidth = width;
    g.beginPath();
    order.forEach((idx, k) => { const p = P[idx]; if(!p) return; k ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1]); });
    const f = P[order[0]]; if(f) g.lineTo(f[0], f[1]);
    g.stroke(); g.restore();
  };
  const nn = (qtmData.baseline && qtmData.baseline.nn) || {};
  const q = (qtmData.tsp && qtmData.tsp.quantum) || {};
  line(nn.order, "rgba(240,140,30,.55)", [5, 4], 1.6);
  line(q.order, "rgba(53,230,212,.95)", [], 2.2);
  P.forEach((p, i) => {
    g.beginPath(); g.arc(p[0], p[1], 8, 0, 6.2832);
    g.fillStyle = "rgba(6,14,24,.95)"; g.fill();
    g.strokeStyle = "rgba(96,168,224,.75)"; g.lineWidth = 1.2; g.stroke();
    g.fillStyle = "#cfe6f5"; g.font = "600 11px ui-monospace,monospace";
    g.textAlign = "center"; g.textBaseline = "middle";
    g.fillText(String.fromCharCode(65 + i), p[0], p[1] + .5);
  });
  g.textAlign = "left"; g.font = "10px ui-monospace,monospace";
  g.fillStyle = "rgba(53,230,212,.9)"; g.fillText("— 量子 CIM", 10, H - 10);
  g.fillStyle = "rgba(240,140,30,.8)"; g.fillText("--- 最近邻", 96, H - 10);
}
function renderQtm(j){
  qtmData = j;
  const q = (j.tsp && j.tsp.quantum) || {}, nn = (j.baseline && j.baseline.nn) || {};
  const ls = j.last_solve || {};
  const quota = j.quota || {}, f = quota.fast || {}, u = quota.ultra || {};
  $("qQuota").textContent = (f.available != null ? f.available : "--") + " / " + (u.available != null ? u.available : "--");
  $("qRoute").textContent = qOrder(q.order) + (q.length != null ? " · " + q.length + "m" : "");
  $("qNN").textContent = qOrder(nn.order) + (nn.length != null ? " · " + nn.length + "m" : "");
  const gap = (q.length != null && nn.length) ? (1 - q.length / nn.length) * 100 : null;
  $("qGap").textContent = gap != null ? gap.toFixed(2) + "%" : "--";
  $("qTasks").textContent = (j.tasks_succeeded || 0) + "/" + (j.tasks_total || 0) + " · " + (q.n_vars || "--") + " 变量"
    + (ls.tier ? " · " + ls.tier : "");
  $("qT").textContent = j.live ? (j.quota_live ? "云端在线" : "已接密钥") : "离线回执";
  const exact = (j.baseline && j.baseline.exact) || {};
  const liveSolve = !!(q.live || ls.live);
  $("qNote").textContent = (liveSolve ? (ls.repaired ? "云端 CIM + 量子引导修复" : "真实云端 CIM 求解")
      : (j.live ? "密钥已接入 · 点「重算路径」发真实 CIM 任务" : "回放真实云端回执（未接密钥）"))
    + (ls.samples ? " · 合法采样 " + (ls.valid_samples || 0) + "/" + ls.samples : "")
    + (exact.length != null ? " · 精确最优 " + exact.length + "m" : "")
    + " · 能量 " + (q.energy != null ? q.energy : "--");
  drawQRoute();
}
async function pollQtm(){
  if(qtmBusy) return; qtmBusy = true;
  try {
    const r = await fetch(QTM_BASE + "/api/summary", { cache: "no-store" });
    if(!r.ok) throw new Error("http " + r.status);
    renderQtm(await r.json());
  } catch(e) { $("qT").textContent = "未连接"; }
  finally { qtmBusy = false; }
}
$("qSolve").onclick = async () => {
  const pts = (qtmData && qtmData.tsp && qtmData.tsp.points) || null;
  $("qSolve").textContent = "求解中…";
  try {
    const r = await fetch(QTM_BASE + "/api/solve", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(pts ? { points: pts } : {}) });
    const j = await r.json();
    if(!j.ok) throw new Error(j.err || "求解失败");
    const q = j.quantum || {};
    if(q.valid === false){
      toast("云端 " + (q.samples || 0) + " 个采样均不满足约束，保留上一条合法路径");
    } else {
      if(q.order) { qtmData.tsp.quantum = q; qtmData.last_solve = q; }
      if(j.nn) qtmData.baseline.nn = j.nn;
      if(j.exact) qtmData.baseline.exact = j.exact;
      renderQtm(qtmData);
      toast(q.live ? ("云端 CIM 求解完成 · " + q.length + "m · " + (j.elapsed_s || "?") + "s · 合法采样 "
        + (q.valid_samples || 0) + "/" + (q.samples || 0)) : "已用真实回执 + 本地基线重算");
    }
  } catch(e) { toast("量子求解失败：" + e.message); }
  finally { $("qSolve").textContent = "重算路径"; }
};
setInterval(pollQtm, 4000);
pollQtm();

/* ================= 融合：:8770 任务层 ================= */
const MI = "/api/mission";
let occTs = 0, mLogSeen = 0;
function mEsc(v){ return String(v==null?"":v).replace(/&/g,"&amp;").replace(/</g,"&lt;"); }

let pollOccMetaBusy = false;
async function pollOccMeta(){
  if (pollOccMetaBusy) return; pollOccMetaBusy = true;
  try { await pollOccMetaInner(); } finally { pollOccMetaBusy = false; }
}
function renderOcc(m){
  try{
    const stale = !!m.stale;
    const age = m.lidar_age==null ? null : m.lidar_age;
    $("occT").textContent = stale ? "数据过期" : "LIVE";
    $("occMeta").innerHTML =
      `静态 <b>${m.static_cells??0}</b> · 动态 <b>${m.dynamic_cells??0}</b> · 已淡出 <b>${m.faded_total??0}</b><br>`+
      `已探索 <b>${m.known_cells??0}</b> 格 · 雷达龄 <b class="${(age!=null&&age>1)?'bad':''}">${age==null?'--':age.toFixed(2)+'s'}</b>`;
    if(m.ts && m.ts!==occTs){ occTs=m.ts; refreshOcc(); }
  }catch(e){ $("occT").textContent="离线"; }
}
let occBusy = false;
function refreshOcc(){
  if (occBusy) return;            // 上一张还没回来就不叠加请求
  occBusy = true;
  const im = new Image();
  const done = ()=>{ occBusy = false; };
  im.onload = ()=>{ $("occImg").src = im.src; done(); };
  im.onerror = done;
  im.src = MI+"/map?t="+Date.now();
}

const WHO = {llm:"GPT",safety:"安全",veto:"否决",result:"执行",door:"门",
  nav:"本地导航",explorer:"换区域",system:"系统",plan:"计划",step:"步"};
let pollMissionBusy = false;
async function pollMission(){
  if (pollMissionBusy) return; pollMissionBusy = true;
  try { await pollMissionInner(); } finally { pollMissionBusy = false; }
}
function renderMission(j){
  try{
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
let fusedBusy = false;
async function pollFused(){
  if (fusedBusy) return;
  fusedBusy = true;
  try {
    const r = await fetch("/api/fused", {cache:"no-store"});
    if (r.ok) {
      const j = await r.json();
      if (j.mapmeta && !j.mapmeta.error) renderOcc(j.mapmeta);
      else $("occT").textContent = "离线";
      if (j.patrol && !j.patrol.error) renderMission(j.patrol);
      else $("mState").textContent = "离线";
    }
  } catch(e){ $("occT").textContent="离线"; $("mState").textContent="离线"; }
  finally { fusedBusy = false; }
}
setInterval(pollFused, 800);
setInterval(pollGone, 600);
pollGpt();

setInterval(pollState, 700);
setInterval(pollCloud, 500);
window.__jsErrors = [];
window.addEventListener("error", (e) => { window.__jsErrors.push(String(e.message)); });
window.addEventListener("unhandledrejection", (e) => { window.__jsErrors.push("rej:" + String(e.reason)); });
setInterval(() => {
  $("clock").textContent = new Date().toLocaleTimeString("zh-CN", { hour12: false });
  const glInfo = gl ? (gl.getError() === gl.NO_ERROR ? "gl:ok" : "gl:err") : "gl:none";
  document.title = `VBOT巡检 | pts=${nPts} seq=${S.seq} ${glInfo} jsErr=${window.__jsErrors.length} fps=${S.fps.toFixed(0)}`;
}, 500);
pollState(); pollCloud(); bindCam();
requestAnimationFrame(frame);
