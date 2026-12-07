# -*- coding: utf-8 -*-
"""patch_dog_patrol.py —— 用人工整理的补丁把 cp936 损坏的 dog_patrol.py 改回来。

补丁按行号区间给出（自下而上应用），每项 (起始行, 结束行, 新文本列表)。
损坏是"丢了几个字节"，无法反推，只能按语义重写这些行。
"""
import sys

PATH = "robot_dog/robot_dog/dog_patrol.py"

PROMPT_BLOCK = '''    if mode == "door":
        sys_prompt = (
            "你是 Vbot 机器狗的找门决策大脑。任务：在这间屋子里找到可以出去的门"
            "（房间门/玻璃门/出口/门洞/走廊开口都算），并走到门前。\\n\\n"
            "每一步都必须先在 JSON 里报告门的观测：\\n"
            '  "door":{"seen":true,"bearing_deg":-25,"dist_m":2.4,'
            '"kind":"玻璃门","note":"左前方白色门框"}\\n'
            "bearing_deg 以画面正中为 0，左负右正；看不见门就 seen:false。\\n\\n"
            + actions +
            "规则：\\n"
            "1. 看见门：先用 turn_left/turn_right 把门转到画面正中（bearing 绝对值<15），"
            "再 forward 接近；每步 dist≤0.6\\n"
            "2. 没看见门：朝雷达净空最大的方向探索，优先原地转向扫视（angle 0.4~0.6），"
            "不要连续前进撞墙\\n"
            "3. 门在净空小的方向也要报告，但先用小步（0.2~0.3）试探，绝不硬闯\\n"
            "4. 走到门前约 0.5~0.8 米、门在正前方时输出 "
            '{"why":"已到门前","action":"stop","done":true,"door":{...}}\\n'
            "5. 有人挡路就绕开或原地等待转向，不要撞人\\n"
            "6. **不许原地打转**：如果已经累计转过约一圈（360°）还没看到门，"
            "必须朝净空≥0.5m 且还没去过的方向走出去 0.4~0.6m，换一个区域继续找；"
            "屋子大就要一个区域一个区域往外走，直到找到门\\n"
            "7. dist≤1.2，angle≤0.8；只输出一个 JSON，不要多余文字"
        )
    else:
        sys_prompt = (
            "你是 Vbot 机器狗的自主巡逻决策大脑。你只能通过下面的动作控制机器狗，"
            "所有动作都会被安全监督器审核，可能被否决。\\n\\n"
            + actions +
            "规则：\\n"
            "1. 目标是自主巡逻：覆盖更多区域，优先走向雷达净空大、画面开阔的方向\\n"
            "2. 前方障碍（椅子/桌子/线缆/展台）就转向，不要硬闯；低速小心通过\\n"
            "3. 动作幅度可以大一些，dist 不要超过 1.2，angle 不要超过 0.8\\n"
            "4. 有人靠近、环境不安全、或巡逻目标达成时输出 stop\\n"
            "5. 结合雷达 8 扇区净空和这张第一人称照片判断，只输出一个 JSON"
        )
    sys_prompt += (
        "\\n\\n环境记忆（必须使用，这是你不打转的关键）：\\n"
        "A. 观测里的 env.ascii 是你周围 18m 的字符地图，北在上西在左："
        "@=你自己 . 可走 #=障碍 ?=没探索 * =未探索边界；"
        "env.frontiers 是未探索区域的坐标和距离，env.explored_pct 是已探索比例。\\n"
        "B. 你会收到第二张图（俯视栅格地图），那是你自己建出来并记下来的环境，"
        "白可走、黑障碍、灰未探索、紫圈是待探索边界。\\n"
        "C. 决策前先在心里做三件事：①看 map 图/ascii 判断哪片区域已经走过、哪片空白；"
        "②如果当前区域的可走空间已经被你走完（frontiers 里近处没有可选项，"
        "或 frontier 距离都 >4m），就不要在原地转，直接朝最近的前沿 * 或空旷方向走出去；"
        "③如果 env.recent_actions 显示你最近 3 步都是同一方向的转向，"
        "禁止再转同类方向，改成前进 0.35~0.5m 或换另一侧转向。\\n"
        "D. 你拥有全部决策权：怎么走、往哪探索你说了算；"
        "只有安全监督器（净空不足会否决）会拦住危险动作。\\n"
    )
    msgs = [{"role": "system", "content": sys_prompt}]
    for h in history[-6:]:
        msgs.append(h)
    obs_text = f"当前观测：\\n{json.dumps(obs, ensure_ascii=False)}\\n\\n请决策下一步。"
    parts = [{"type": "text", "text": obs_text}]
    if image_b64:
        parts.append({"type": "text", "text": "图1 = 第一人称相机实时画面："})
        parts.append({"type": "image_url",
                      "image_url": {"url": "data:image/jpeg;base64," + image_b64}})
    if map_b64:
        parts.append({"type": "text", "text":
                      "图2 = 你自己建出来并记住的俯视占据栅格地图（以探照灯中央为你自己）："
                      "白=可走、黑=障碍、灰=还没探索过、蓝线=我建议的路径、"
                      "紫色圆圈=未探索的边界（去这些地方才能扩大地图）、红块=你当前所在位置。"
                      "图2 是你的长期记忆，用它判断哪些区域走过了、哪些还没走。"})
        parts.append({"type": "image_url",
                      "image_url": {"url": "data:image/png;base64," + map_b64}})
'''

PATCHES = [
    (890, 890, ['    print(f"[patrol] http://127.0.0.1:{args.port}/  狗={DOG}  LLM={LLM_MODEL}", flush=True)']),
    (786, 786, ['            # 本地自建栅格图（不依赖狗的 SLAM 服务）：/api/map 出 PNG，/api/mapmeta 出摘要',
                '            if self.path.startswith("/api/mapmeta"):']),
    (746, 746, ['            self.add("system", content=f"巡逻结束，共 {self.step} 步，位移 {d}")']),
    (731, 731, ['                history.append({"role": "user", "content": "动作已执行，继续巡逻。"})']),
    (692, 692, ['                    self.add("system", content=f"未知动作 {a}，跳过")']),
    (678, 678, ['                                        "content": f"被安全监督器否决：{reason}。请换方向。"})']),
    (665, 668, ['                            self.add("exec", tool="turn_left", note="转向空旷侧")',
                '                        elif best in (5, 6, 7):',
                '                            turn = turn_goal(-MAX_TURN)',
                '                            self.add("exec", tool="turn_right", note="转向空旷侧")']),
    (643, 643, ['                # 没看见门时，动作生成由图上规划主导（GPT 仍拥有 stop / 报门 / 否决权）',
                '                # 看见门后交回 GPT 做接近。',
                '                if self.planner and not (self.door or {}).get("seen"):']),
    (633, 634, ['                                    f"看见{d.get(\'kind\') or \'门\'}：方位 {d.get(\'bearing_deg\')}°，"',
                '                                    f"距离约 {d.get(\'dist_m\')}m。{d.get(\'note\') or \'\'}"']),
    (616, 616, ['                            f"但八方净空都 <0.45m，无路可退，原地等待"))']),
    (610, 612, ['                            f"原地扫视 {math.degrees(self.scan_accum):.0f}° 未见门 → "',
                '                            f"向{SECTORS[force[\'sector\']]}（净空 {force[\'clearance\']:.2f}m）"',
                '                            f"走出去 {force[\'dist\']}m 换区域"))']),
    (605, 605, ['                # 任务规则：原地扫视满一圈还没看到门 → 必须离开本区域去别处找',
                '                if self.mode == "door" and self.scan_accum >= 5.5 and not self.forced_escape:']),
    (601, 601, ['                # 栅格访问记录：0.5m 一格，用来判断"这个方向去过没有"',
                '                cell = (round(pose.get("x", 0) / 0.5), round(pose.get("y", 0) / 0.5))']),
    (573, 573, ['                        "legend": "@=自己 .=可走 #=障碍 ?=未探索 *=未探索边界；北在上，西在左",']),
    (544, 544, ['                mx = self._map_update(st)  # 建图：位姿+雷达 → 栅格 → PNG/JSON/NPZ']),
    (519, 520, ['        label = "找门" if mode == "door" else "巡逻"',
                '        self.add("system", content=(',
                '            f"开始{label}：{goal}（最多 {max_steps} 步，"',
                '            f"看图决策={\'开\' if self.vision else \'关\'}）"))']),
    (500, 501, ['                "why": (f"规划：沿 A* 路径（{len(best_path)} 格）前往边界{tk}，"',
                '                        f"前视 {math.hypot(dx, dy):.2f}m，前进 {step_d:.2f}m"),']),
    (494, 495, ['                    "why": (f"规划：前往未探索边界{tk}（{size} 格 / {d:.1f}m），"',
                '                            f"先转向 {math.degrees(err):+.0f}° 对准 A* 路径"),']),
    (452, 452, ['        """从图上选一个未探索边界，A* 出路径，返回沿路径的下一步动作。"""']),
    (443, 443, ['        """长期记忆落盘：PNG（给人看）+ JSON（给 GPT/面板）+ NPZ（重启接着建）。"""']),
    (425, 425, ['        fr = getattr(self, "_last_fr", [])   # 偶数拍复用上次结果，避免 GPT 看到"无前沿"']),
    (421, 421, ['        if self.map_calls % 2 == 1:  # frontier 搜索较贵（BFS），两拍算一次',
                '            try:']),
    (412, 412, ['        """把当前位姿 + 雷达点并进栅格图，并维护可展示的地图摘要。"""']),
    (407, 407, ['                        f"去{SECTORS[i]}（净空 {c:.2f}m）方向探索"),']),
    (379, 379, ['        """扫视一圈无目标：按 0.5m 栅格找净空够 + 没去过的方向走出去。"""']),
    (366, 367, ['                kw["content"] = "执行 %s → %s %s（%.1fs，位移 %.2fm）" % (',
                '                    p, ok, st, kw.get("secs", 0), kw.get("moved", 0),']),
    (344, 344, ['        # ---- 建图 / 记忆 / 规划（用户要求的四层架构）---']),
    (321, 321, ['# ---------------- 巡逻 ----------------']),
    (242, 306, PROMPT_BLOCK.splitlines()),
    (228, 228, ['            time.sleep(1.0 + k)          # 瞬时网络错误退避重试',
                '    raise RuntimeError(last or "curl failed")']),
    (194, 196, ['# ---------------- LLM（curl 走网关：urllib 对该端点被 SSL 拦截）----------------',
                'LLM_TIMINGS = []          # 最近若干次调用耗时（秒），供监控调优',
                '_TRANSIENT_RC = {6, 7, 18, 28, 35, 52, 55, 56}   # DNS/连接/SSL/超时/空回程']),
    (181, 181, ['    """官方 atom/rotate_param.json 预设。正数=逆时针。"""']),
    (154, 154, ['# ---------------- 官方动作构造 ----------------']),
    (150, 151, ['        return True, f"运动方向最近障碍 {m:.2f}m < {EMERGENCY_FRONT}m"',
                '    return False, f"运动方向最近障碍 {m:.2f}m 正常"']),
    (139, 139, ['        return True, "雷达无回波"']),
    (135, 136, ['    侧后方贴近障碍不该打断原地扫视。"""']),
    (128, 130, ['        return True, (f"{SECTORS[idx]} 净空 {c:.2f}m < {SAFE_DIST}m："',
                '                      f"窄通道低速试探，步长上限 {max(0.12, c - 0.25):.2f}m"), c',
                '    return True, f"{SECTORS[idx]} 净空 {c:.2f}m 通过", c']),
    (125, 125, ['        return False, f"{SECTORS[idx]} 净空 {c:.2f}m < 紧急阈值 {EMERGENCY}m", c']),
    (112, 112, ['        return False, f"姿态 {posture}，禁止运动", None']),
    (108, 108, ['    """返回 (allow, reason, clearance)。用结构化字段，不靠字符串匹配。"""']),
    (91, 91, ['    """8 扇区最近距离（机器人坐标系：x 前 y 左）。"""']),
    (89, 89, ['# ---------------- 安全监督器 ----------------']),
    (76, 77, ['    """取狗状态，瞬时超时/断连自动重试。',
              '',
              '    真机上 collector 偶尔被 aorta 子进程拖住 >12s，原来一次超时就把整轮巡逻打死',
              '    （实测 step=2 时 TimeoutError 直接结束）。这里重试并在彻底失败时抛最后一个错。',
              '    """']),
    (54, 54, ['SECTORS = ["正前", "左前", "左中", "左后", "正后", "右后", "右中", "右前"]']),
    (50, 52, ['EMERGENCY = 0.32        # 紧急停止阈值',
              'EMERGENCY_FRONT = 0.22  # 运动方向紧急阈值（侧后方贴近不打断原地扫视）',
              'MAX_STEP = 1.20         # 单步平移上限（官方上限 1.5m，加大以减少"每米决策次数"）',
              'MAX_TURN = 0.80         # 单步转向上限（官方上限 0.8rad）',
              'MAX_STEPS = 40          # 一次巡逻最多步数',
              'MOVE_WINDOW = 5.0       # 每步执行观察窗口（秒）',
              'NO_LLM = os.environ.get("DOG_NO_LLM", "") == "1"  # =1 跳过 GPT，纯规划跑（兜底）',
              '# 官方 BaseActionMethod 枚举（历史遗留：现在用 base_action.XXX 字符串，不用数字）',
              'TASK_ENUM = {"ROTATE": 0, "FORWARD": 1, "BACK": 2, "MOVE_BACKWARD": 2,',
              '             "LEFT": 3, "RIGHT": 4, "NAVIGATE_TO": 5, "HEAD": 6}']),
    (6, 8, ['架构：    大脑（本进程）：             身体（狗上的 dog_collector.py）：',
            '    ├─ 读真机状态 ←──────────  /api/state（位姿/雷达/运动状态/电池）',
            '    ├─ 拍一张第一人称图 ←────── /api/left.jpg',
            '    ├─ 安全监督器（硬规则，有否决权）',
            '    ├─ GPT-6.1-sol 看图决策',
            '    └─ 下发动作    ──────────→ /api/action（官方 aorta action send 两段式）']),
    (16, 16, ['    5. 动作后复测：净空骤降 < EMERGENCY → 发官方 stop']),
]


def main(path=PATH):
    raw = open(path, "rb").read()
    bom = raw[:3] == b"\xef\xbb\xbf"
    lines = raw.decode("utf-8-sig").splitlines()
    for start, end, new in sorted(PATCHES, key=lambda x: -x[0]):
        assert 1 <= start <= end <= len(lines), (start, end, len(lines))
        lines[start - 1:end] = new
    txt = "\n".join(lines) + "\n"
    open(path, "wb").write((b"\xef\xbb\xbf" if bom else b"") + txt.encode("utf-8"))
    left = [(i + 1, l) for i, l in enumerate(lines) if "?" in l]
    print(f"打好补丁，{len(lines)} 行；仍含问号 {len(left)} 行")
    for i, l in left:
        print(f"  L{i} {l[:110]}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else PATH)
