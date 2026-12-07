import io
p = r"D:\视觉抓取\inspect\server.py"
s = io.open(p, encoding="utf-8").read()
s = s.replace("""        # 深度图（彩色）
        d8 = np.zeros_like(z, dtype=np.uint8)
        cnt = disp[m]
        if cnt.size:
            lo, hi = np.percentile(cnt, 2), np.percentile(cnt, 98)
            lo, hi = max(lo, 1.0), max(hi, lo + 1.0)
            d8 = np.clip((np.where(np.isnan(z), 0, z) - 0.2) / (6.0 - 0.2) * 255, 0, 255).astype(np.uint8)
""", """        # 深度图（彩色）
        d8 = np.clip((np.where(np.isfinite(z), z, 0.0) - 0.2) / (6.0 - 0.2) * 255, 0, 255).astype(np.uint8)
""")
io.open(p, "w", encoding="utf-8").write(s)
print("patched")
