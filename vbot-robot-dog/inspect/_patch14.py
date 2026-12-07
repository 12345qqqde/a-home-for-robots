import io
p = r"D:\视觉抓取\inspect\index.html"
t = io.open(p, encoding="utf-8").read()
t = t.replace("vC = aPos.y;", "vC = vec3(aPos.y);")
io.open(p, "w", encoding="utf-8").write(t)
print("patched VS_LINE")
