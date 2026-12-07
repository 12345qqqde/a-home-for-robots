// Sandbox-safe runtime verification of the showcase page's JS (no browser needed).
const fs = require("fs");
const html = fs.readFileSync("D:\\视觉抓取\\preview.html", "utf8");
const m = html.match(/<script>([\s\S]*?)<\/script>/);
if (!m) { console.log("NO SCRIPT FOUND"); process.exit(1); }
const code = m[1];

function makeEl(tag) {
  const e = {
    tagName: tag, attrs: {}, children: [], style: {}, dataset: {}, _html: "",
    textContent: "", offsetWidth: 1280, offsetHeight: 800,
    classList: { add(){}, remove(){}, contains(){return false} },
    setAttribute(k, v) { this.attrs[k] = v; },
    appendChild(c) { this.children.push(c); return c; },
    addEventListener() {}, onclick: null,
    getContext() { return ctxStub; },
    querySelectorAll() { return []; },
  };
  Object.defineProperty(e, "innerHTML", { get(){return this._html;}, set(v){this._html=v; this.children=[];} });
  return e;
}
const ctxStub = new Proxy({}, { get: (t, p) => {
  if (p === "canvas") return { width: 1280, height: 800 };
  return typeof t[p] !== "undefined" ? t[p] : function(){};
}, set: (t,p,v)=>{t[p]=v;return true;} });

const cache = {};
const document = {
  createElementNS: (ns, tag) => makeEl(tag),
  createElement: (tag) => makeEl(tag),
  getElementById: (id) => (cache[id] || (cache[id] = makeEl("div"))),
  querySelectorAll: () => [],
};
class IntersectionObserver { constructor(){} observe(){} unobserve(){} }
const requestAnimationFrame = () => {};   // run particle loop once, no infinite recursion
const addEventListener = () => {};
const devicePixelRatio = 1;

let errors = [];
try {
  const fn = new Function("document","IntersectionObserver","requestAnimationFrame","addEventListener","devicePixelRatio","console", code);
  fn(document, IntersectionObserver, requestAnimationFrame, addEventListener, devicePixelRatio, console);
} catch (e) { errors.push(e.stack || String(e)); }

// report what got rendered
const ids = ["routeSvg","energySvg","augTasks","augEnergySvg","trajSvg","trajLegend","devSvg","timeline"];
console.log("=== RENDER CHECK ===");
for (const id of ids) {
  const e = cache[id];
  const n = e ? e.children.length : 0;
  console.log(id.padEnd(16), "children:", n, n > 0 ? "OK" : "EMPTY!");
}
// count svg shapes specifically
function countTags(e, tag){ let c=0; if(!e)return 0; if(e.tagName===tag)c++; for(const ch of e.children)c+=countTags(ch,tag); return c; }
console.log("routeSvg paths:", countTags(cache.routeSvg,"path"), "circles:", countTags(cache.routeSvg,"circle"));
console.log("energySvg rects:", countTags(cache.energySvg,"rect"));
console.log("augEnergySvg rects:", countTags(cache.augEnergySvg,"rect"));
console.log("trajSvg paths:", countTags(cache.trajSvg,"path"));
console.log("devSvg rects:", countTags(cache.devSvg,"rect"));
console.log("augTasks cards:", cache.augTasks ? cache.augTasks.children.length : 0);
console.log("timeline items:", cache.timeline ? cache.timeline.children.length : 0);
if (errors.length) { console.log("\n=== JS ERRORS ===\n" + errors.join("\n")); process.exit(2); }
console.log("\nNO JS RUNTIME ERRORS ✓");