"""静态体检 dog_patrol.py：
1) % 格式化的占位符个数 vs 实参个数（这次致命 bug 就是 5 占位 6 实参）
2) 列出低频汉字，人工扫一眼有没有修复时留下的乱码字
"""
import ast
import collections
import re
import sys

P = sys.argv[1] if len(sys.argv) > 1 else r"D:\视觉抓取\robot_dog\robot_dog\dog_patrol.py"
src = open(P, encoding="utf-8-sig").read()
tree = ast.parse(src)
lines = src.splitlines()

SPEC = re.compile(r"%[-+ #0]*[\d*]*(?:\.[\d*]+)?[hlL]?[diouxXeEfFgGcrsa%]")


def count_specs(s):
    return len([m for m in SPEC.findall(s) if m != "%%"])


print("=== % 格式化实参数检查 ===")
bad = 0
for n in ast.walk(tree):
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod) \
            and isinstance(n.left, ast.Constant) and isinstance(n.left.value, str):
        need = count_specs(n.left.value)
        r = n.right
        if isinstance(r, ast.Tuple):
            got = len(r.elts)
        elif isinstance(r, (ast.Dict, ast.DictComp)):
            got = -1          # 映射式，跳过
        else:
            got = 1
        if got >= 0 and got != need:
            bad += 1
            print(f"  L{n.lineno}: 占位 {need} 实参 {got}  <<< 不匹配")
            print(f"      {lines[n.lineno-1].strip()[:150]}")
print("  不匹配数:", bad)

print()
print("=== .format / f-string 之外的可疑残留 ===")
freq = collections.Counter(ch for ch in src if "\u4e00" <= ch <= "\u9fff")
rare = [(c, n) for c, n in freq.items() if n <= 2]
rare.sort(key=lambda x: x[1])
print("  汉字种类:", len(freq), " 低频(<=2次):", len(rare))
print("  " + " ".join(f"{c}{n}" for c, n in rare))

print()
print("=== 语法/编译 ===")
try:
    compile(src, P, "exec")
    print("  compile OK")
except SyntaxError as e:
    print("  SyntaxError:", e)
