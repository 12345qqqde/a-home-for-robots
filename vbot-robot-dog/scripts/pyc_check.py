# -*- coding: utf-8 -*-
"""坐实「执行的字节码 != 磁盘源码」：现场编译磁盘源码反汇编，与运行时字节码对比。"""
import dis
import importlib.util
import marshal
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "robot_dog", "robot_dog"))
import autonomy_core as AC

TARGET = os.path.abspath(AC.__file__)
print("AC.__file__      = %s" % AC.__file__)
print("abspath          = %s" % TARGET)
print("文件实际大小      = %d" % os.path.getsize(TARGET))
print("文件 mtime       = %.3f" % os.path.getmtime(TARGET))

print("\n=== 磁盘源码里所有 goal 下标 ===")
src_lines = open(TARGET, encoding="utf-8").read().split("\n")
for i, l in enumerate(src_lines, start=1):
    if "goal[" in l or "self.goal" in l:
        print("  %4d| %s" % (i, l.rstrip()))

print("\n=== 现场编译磁盘源码，反汇编 loop_l1 里 atan2 那一段 ===")


def show_goal_subscripts(code, tag):
    ins = list(dis.get_instructions(code))
    hits = []
    for idx, i in enumerate(ins):
        if i.opname == "LOAD_ATTR" and i.argval == "goal":
            # 向后找最近的 LOAD_CONST + BINARY_SUBSCR
            for j in range(idx + 1, min(idx + 4, len(ins))):
                if ins[j].opname == "BINARY_SUBSCR":
                    for k in range(idx + 1, j):
                        if ins[k].opname == "LOAD_CONST":
                            hits.append((i.offset, ins[k].offset,
                                         repr(ins[k].argval), ins[j].offset))
                    break
    print("  [%s] goal 下标常量: %s" % (tag, hits))
    return hits


fresh = compile(open(TARGET, encoding="utf-8").read(), TARGET, "exec")
fresh_l1 = None
for c in fresh.co_consts:
    if hasattr(c, "co_name") and c.co_name == "Autonomy":
        for cc in c.co_consts:
            if hasattr(cc, "co_name") and cc.co_name == "loop_l1":
                fresh_l1 = cc
if fresh_l1 is None:
    print("  没找到 loop_l1")
else:
    show_goal_subscripts(fresh_l1, "磁盘源码现场编译")

print("\n=== 运行时（已导入模块）的 loop_l1 ===")
run_l1 = AC.Autonomy.loop_l1.__code__
show_goal_subscripts(run_l1, "运行时")

print("\n=== pyc 头部 vs 实际文件 ===")
pyc = os.path.join(os.path.dirname(TARGET), "__pycache__",
                   "autonomy_core.cpython-%d%d.pyc" % sys.version_info[:2])
if os.path.exists(pyc):
    with open(pyc, "rb") as f:
        head = f.read(16)
    magic, flags, mtime, size = struct.unpack("<4sIII", head)
    print("  pyc 记录的源码 mtime = %.3f" % mtime)
    print("  pyc 记录的源码 size  = %d" % size)
    print("  实际源码 mtime       = %.3f  → %s"
          % (os.path.getmtime(TARGET),
             "一致" if abs(mtime - os.path.getmtime(TARGET)) < 0.001 else "不一致"))
    print("  实际源码 size        = %d  → %s"
          % (os.path.getsize(TARGET),
             "一致" if size == os.path.getsize(TARGET) else "不一致"))
    print("  pyc 文件大小         = %d" % os.path.getsize(pyc))
    print("  运行时 code 的 co_filename = %s" % run_l1.co_filename)
    print("  运行时 code 的 co_firstlineno = %s" % run_l1.co_firstlineno)
else:
    print("  本地没有 pyc")

print("\n=== 树里所有 autonomy_core.py ===")
root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
for dp, dn, fn in os.walk(root):
    for f in fn:
        if f == "autonomy_core.py":
            p = os.path.join(dp, f)
            print("  %-70s %8d  mtime=%.0f"
                  % (os.path.relpath(p, root), os.path.getsize(p), os.path.getmtime(p)))

print("\n=== 运行时 vs 现场编译 字节码是否相同 ===")
if fresh_l1 is not None:
    a = marshal.dumps(run_l1)
    b = marshal.dumps(fresh_l1)
    print("  运行时 marshal 长度 = %d" % len(a))
    print("  现场编译 marshal 长度 = %d" % len(b))
    print("  字节码%s" % ("完全相同" if a == b else "不同 ← 执行的不是磁盘源码"))
