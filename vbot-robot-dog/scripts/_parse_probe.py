# -*- coding: utf-8 -*-
import importlib.util
spec = importlib.util.spec_from_file_location("dv", "/tmp/dog_voice.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
for s in (u"状态", u"停下", u"说 你好", u"前进半米", u"站起"):
    print(repr(s), "->", m.parse(s))
