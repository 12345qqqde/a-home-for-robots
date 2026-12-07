import io

p = r"D:\视觉抓取\robot_dog\robot_dog\dog_patrol.py"
s = io.open(p, encoding="utf-8").read()
orig = s

# 1) 动作等待窗口 5s → 10s：实测 RCP 单步 2~7s，5s 会把还在走的任务判 PENDING 并取消
a = 'r = http_post("/api/action", {"goal": goal_json}, timeout=15)'
b = 'r = http_post("/api/action", {"goal": goal_json, "timeout": 10}, timeout=22)'
print("action-post:", s.count(a))
s = s.replace(a, b)

# 2) 急停不再终结整轮：停下 → 作废计划 → 下一拍原地转向脱困；连急停 3 次才收工
a2 = """                    if emg:
                        self.add("safety", content=f"紧急停止：{why}", veto=True)
                        http_post("/api/stop", {})
                        break"""
b2 = """                    if emg:
                        self.emg_streak += 1
                        self.add("safety",
                                 content=f"紧急停止：{why}（第 {self.emg_streak} 次）", veto=True)
                        try:
                            http_post("/api/stop", {})
                        except Exception:
                            pass
                        self.plan_queue = []
                        if self.emg_streak >= 3:
                            self.add("system", content="连续 3 次急停，判定被困，结束本轮")
                            break
                        # 原地转向不改变净空，用它脱困，而不是把整轮任务带走
                        clv = [c if c is not None else -1 for c in cl]
                        best = int(np.argmax(clv))
                        ang = MAX_TURN if best in (1, 2, 3) else -MAX_TURN
                        self.add("exec", tool="turn_left" if ang > 0 else "turn_right",
                                 note="急停后原地转向脱困")
                        try:
                            http_post("/api/action",
                                      {"goal": turn_goal(ang), "timeout": 10}, timeout=22)
                        except Exception:
                            pass
                        self.step += 1
                        history.append({"role": "user",
                                        "content": f"触发急停：{why}。已原地转向脱困，请重新决策。"})
                        continue"""
print("emergency:", s.count(a2))
s = s.replace(a2, b2)

# 3) 计数器初始化 + 正常走一步就清零
a3 = "        self.plan_queue = []\n"
b3 = "        self.plan_queue = []\n        self.emg_streak = 0\n"
print("init:", s.count(a3))
s = s.replace(a3, b3, 1)

a4 = """                else:
                    self.turn_streak = 0
                    self.scan_accum = 0.0
                    self.forced_escape = False"""
b4 = """                else:
                    self.turn_streak = 0
                    self.scan_accum = 0.0
                    self.forced_escape = False
                if r.get("ok"):
                    self.emg_streak = 0"""
print("reset:", s.count(a4))
s = s.replace(a4, b4)

# 4) /api/patrol 暴露计划队列
a5 = '"llm_secs": list(LLM_TIMINGS[-8:]),'
b5 = ('"llm_secs": list(LLM_TIMINGS[-8:]),\n'
      '                      "plan_queue": [{"action": q.get("action"),\n'
      '                                      "dist": q.get("dist"),\n'
      '                                      "angle": q.get("angle")}\n'
      '                                     for q in PT.plan_queue],')
print("payload:", s.count(a5))
s = s.replace(a5, b5)

compile(s, p, "exec")
io.open(p, "w", encoding="utf-8", newline="\n").write(s)
print("compile OK, changed:", s != orig, "len", len(s))
