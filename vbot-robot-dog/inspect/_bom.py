import io
p = r"D:\视觉抓取\inspect\start_inspect.ps1"
t = io.open(p, encoding="utf-8").read()
data = t.encode("utf-8")
io.open(p, "wb").write(b"\xef\xbb\xbf" + data)
print("bom added")
