# -*- coding: utf-8 -*-
"""决定性检查：源码第 984 行到底是什么字节？为什么编译出 goal["x"]？"""
import dis
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "robot_dog", "robot_dog"))
import autonomy_core as AC

TARGET = os.path.abspath(AC.__file__)
raw = open(TARGET, "rb").read()
text = raw.decode("utf-8")
lines = text.split("\n")

print("=== 第 984 行 repr（逐字符真相）===")
print(repr(lines[983]))

print("\n=== 该行里 goal 下标的逐字符切片 ===")
ln = lines[983]
i = 0
while True:
    j = ln.find("goal[", i)
    if j < 0:
        break
    seg = ln[j:j + 12]
    print("  pos=%-4d %-14r  下标字符=%r"
          % (j, seg, ln[j + 5:j + 6]))
    i = j + 1

print("\n=== 原始字节里搜 goal[\"x\"] / goal[0] ===")
for pat in (b'goal["x"]', b"goal['x']", b"goal[0]", b"goal[1]"):
    print("  %-14r 出现 %d 次" % (pat, raw.count(pat)))

print("\n=== 把该表达式单独编译并反汇编 ===")
expr = 'math.atan2(self.goal[1] - pose["y"], self.goal[0] - pose["x"]) - pose["yaw"]'
print("表达式: %s" % expr)
c = compile(expr, "<probe>", "eval")
for i in dis.get_instructions(c):
    print("  off=%-4d %-18s %s" % (i.offset, i.opname, repr(i.argval)[:40]))

print("\n=== 运行时 loop_l1 原始指令 off 366..416 ===")
code = AC.Autonomy.loop_l1.__code__
for i in dis.get_instructions(code):
    if 366 <= i.offset <= 416:
        print("  off=%-4d %-18s %s" % (i.offset, i.opname, repr(i.argval)[:40]))

print("\n=== loop_l1.co_consts 里有没有 0 和 'x' ===")
cs = code.co_consts
print("  0  in co_consts: %s" % (0 in cs))
print("  'x' in co_consts: %s" % ("x" in cs))
print("  'y' in co_consts: %s" % ("y" in cs))
print("  1  in co_consts: %s" % (1 in cs))
print("  co_consts 前 30 个: %s" % [repr(x)[:20] for x in cs[:30]])

print("\n=== loop_l1 里所有 BINARY_SUBSCR 前一个 LOAD_CONST ===")
ins = list(dis.get_instructions(code))
for k, i in enumerate(ins):
    if i.opname == "BINARY_SUBSCR" and k > 0:
        prev = ins[k - 1]
        print("  off=%-4d 前一条 off=%-4d %-12s %s"
              % (i.offset, prev.offset, prev.opname, repr(prev.argval)[:30]))
