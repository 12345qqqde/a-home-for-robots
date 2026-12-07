import asyncio, json
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={"width":1920,"height":1080})
        errs=[]
        pg.on("console", lambda m: errs.append(m.type+":"+m.text) if m.type=="error" else None)
        pg.on("pageerror", lambda e: errs.append("pageerror:"+str(e)))
        await pg.goto("http://127.0.0.1:8775/", timeout=25000)
        await pg.wait_for_timeout(9000)
        await pg.screenshot(path=r"D:\视觉抓取\bigscreen\_shot_live2.png", full_page=False)
        data = await pg.evaluate("""() => ({
          clock: document.getElementById('clock').textContent,
          pills: [...document.querySelectorAll('.pill')].map(e=>e.textContent.trim()),
          imgs: ['imgL','imgR','imgD'].map(id=>{const e=document.getElementById(id);return id+':'+(e.naturalWidth||0)+'x'+(e.naturalHeight||0);}),
          depMeta: document.getElementById('depMeta').textContent,
          occMeta: document.getElementById('occMeta').textContent,
          sceneMeta: document.getElementById('sceneMeta').textContent,
          foot: ['fLidar','fVis','fValid','fAlign','fFps','fAgeDog','fAgeVis','fRender'].map(id=>id+'='+document.getElementById(id).textContent).join(' '),
          logMeta: document.getElementById('logMeta').textContent,
          logRows: document.querySelectorAll('#log .row').length,
          kv: document.getElementById('kv').innerText.slice(0,220),
          cuts: [...document.querySelectorAll('.cut')].map(e=>e.id+':'+(e.className.includes('show')?'SHOW':'-')),
          canvases: ['c3d','occ','sec'].map(id=>{
            const cv=document.getElementById(id); if(!cv) return id+':missing';
            const g=cv.getContext('2d'); const d=g.getImageData(0,0,cv.width,cv.height).data;
            let n=0; for(let i=0;i<d.length;i+=4){ if(d[i]+d[i+1]+d[i+2] > 40) n++; }
            return id+':'+cv.width+'x'+cv.height+' painted='+n;
          })
        })""")
        print("STATE:", json.dumps(data, ensure_ascii=False, indent=1))
        print("JS ERRORS:", errs[:5])
        await b.close()
asyncio.run(main())

