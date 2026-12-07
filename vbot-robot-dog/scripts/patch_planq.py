import io

p = r"D:\视觉抓取\robot_dog\robot_dog\dog_patrol.py"
s = io.open(p, encoding="utf-8").read()
old = '"llm_secs": list(LLM_TIMINGS[-8:]),'
new = ('"llm_secs": list(LLM_TIMINGS[-8:]),\n'
       '                      "plan_queue": [{"action": q.get("action"),\n'
       '                                      "dist": q.get("dist"),\n'
       '                                      "angle": q.get("angle")}\n'
       '                                     for q in PT.plan_queue],')
n = s.count(old)
print("occurrences:", n)
if n == 1:
    s = s.replace(old, new)
    io.open(p, "w", encoding="utf-8", newline="\n").write(s)
    print("patched")
compile(s, p, "exec")
print("compile OK")
