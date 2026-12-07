# -*- coding: utf-8 -*-
"""撞后/顶死 → 后撤脱困 离线回放测试（不动狗、不耗电）。

用户指令（2026-12-07）：撞了之后应该往后退，而不是继续原地走动/空转。
这个文件验证三件事：
  A. 真撞 → 停机 + 进入后撤（不是只停）
  B. 顶死（命令在动、机身没挪也没转）→ 触发后撤
  C. 后撤本身有边界：时间到 / 前方净空恢复 → 停；后方无净空 → 不退
所有阈值都从 autonomy_core 常量读取，测试不自己另立一套数。
"""
import sys, os, math, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "robot_dog", "robot_dog"))
import autonomy_core as AC

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print("%s %s%s" % ("PASS" if cond else "FAIL", name,
                        ("  [%s]" % detail) if detail else ""))


class FakeVel:
    def __init__(self):
        self.last = (0.0, 0.0, 0.0)

    def update(self, vx=0.0, vy=0.0, wz=0.0):
        self.last = (vx, vy, wz)


class Harness:
    """最小可用 L0 上下文：只喂 _tick_l0 需要的状态。"""

    def __init__(self, pose=(0.0, 0.0, 0.0)):
        self.SH = {"lock": __import__("threading").Lock(),
                   "lidar": [], "ts": time.time(), "pose": {},
                   "locomotion": {"posture": "STANDING", "motion": "IDLE"},
                   "bms": {"charge_state": "IDLE", "current_ma": -2000.0},
                   "imu": {}, "imu_hist": []}
        self.vel = FakeVel()
        self.a = AC.Autonomy(self.SH, lambda: self.vel, log=lambda s: self.logs.append(s))
        self.logs = []
        self.pose = pose
        self.sync()

    def sync(self):
        x, y, yaw = self.pose
        self.SH["pose"] = {"x": x, "y": y, "yaw": yaw}
        self.SH["ts"] = {"lidar": time.time(), "odom": time.time()}
        self.SH["lidar"] = list(self._pts)

    _pts = []

    def set_pts(self, pts):
        self._pts = pts
        self.sync()

    def move_to(self, x, y, yaw):
        self.pose = (x, y, yaw)
        self.sync()

    def tick(self, ext=(0.0, 0.0), raw=False, fresh=True, age=0.0):
        """跑一拍 L0，返回 (vx, wz)。"""
        self.a.external = True
        self.a.auto = False
        self.a.raw_mode = raw
        self.a.ext_cmd = ext
        self.a.last_cmd = time.time()
        if fresh:
            self.SH["ts"] = {"lidar": time.time() - age,
                             "odom": time.time() - age}
            self.SH["lidar"] = list(self._pts)
        else:
            self.SH["ts"] = {"lidar": time.time() - 99.0, "odom": 0.0}
        self.a._tick_l0(time.time())
        return self.vel.last[0], self.vel.last[2]


def cloud(pts):
    return [(x, y, 0.0, math.hypot(x, y)) for x, y in pts]


def open_field():
    """前方 3m 空旷、后方 2m 空旷。远场（r>BACK_FAR_R=1.2）点足够做位移自证。"""
    return cloud([(3.0, 0.0), (2.5, 1.0), (2.5, -1.0), (-2.0, 0.0), (-1.5, 0.8)])


def open_field_far():
    """远场点 ≥6 个（r>1.2m）—— 退不动判据要靠它们做 ICP。
    真机每帧 900 点里远场是绝大多数，这里只取够用的最小集合。"""
    base = [(3.0, 0.0), (2.6, 1.2), (2.6, -1.2), (2.2, 0.4), (2.2, -0.4),
            (-2.0, 0.0), (-1.8, 0.9), (-1.8, -0.9), (-2.4, 0.3), (-2.4, -0.3)]
    return cloud(base)


def shift_pts(pts, dx, dy):
    """把点云整体平移（模拟狗真的退了 dx,dy —— 雷达装在狗上，世界点反向挪）。"""
    return [(x + dx, y + dy, z, r) for x, y, z, r in pts]


def ff_probe(h, secs):
    """只把「退不动观察窗」的时钟往前拨，不消耗后撤总预算。

    _recover_tick 里退不动判据看的是 now - probe["t"] >= BACK_STALL_CHECK_S，
    而收撤看的是 now >= until。两个时钟在真机上一起走，但测试要分别驱动：
    本函数只动 probe.t，于是「观察窗到了、总预算还剩着」—— 这正是
    「撤到一半发现退不动」那一刻。
    """
    rc = h.a.recover
    if rc and rc.get("probe"):
        rc["probe"]["t"] -= secs


def fast_forward(h, secs):
    """把后撤总预算的时钟整体往前拨（等价于真的过去了 secs 秒）。

    t0 / until / probe.t 都是绝对时刻，一起回拨才自洽。
    只拨 t0 会让 now>=until 立刻成立 —— 窗口在量位移之前就超时收撤了
    （B4 第一版就是这么假失败的，教训写在这里）。
    """
    rc = h.a.recover
    if not rc:
        return
    rc["t0"] -= secs
    rc["until"] -= secs
    ff_probe(h, secs)


def blocked_rear():
    """身后 r>0.52 的最近回波在 0.583m（(-0.50,0.30)）。

    旧契约（已作废）：0.50m 有墙 → 不后撤。
    新契约：0.52<rm<0.613 这一档**不能**判「退不得」—— 实测那正是尾巴自己
    的位置，判死等于被自己的尾巴卡住。应当「未知→慢速退」，由远场位移
    实测是否真退动来决定要不要升级为就地停机。
    """
    return cloud([(3.0, 0.0), (-0.30, 0.0), (-0.28, 0.05), (-0.50, 0.30)])


def wall_front(d):
    return cloud([(d, 0.0), (d, 0.2), (d, -0.2), (-2.0, 0.0), (-1.5, 0.6)])


def hit(a=2.6, ax=-2.5, ay=0.0):
    """注入一次冲击：imu_hist 里放一帧超阈值样本。"""
    now = time.time()
    h = AC.Autonomy
    return [(now, a)], {"a": a, "ax": ax, "ay": ay, "az": 0.3, "t": now}


def feed_imu(h, pp, n=60, span=0.45, ago=0.0):
    """往 imu_hist 灌 n 帧 |a|，峰峰值恰为 pp（模拟电机出力 / 电机没动）。

    真实 IMU 是 110Hz；这里 n 帧铺在 span 秒内，密度与真机同量级。
    pp 来自 scripts\\motor_stuck_probe.py 实测：
      停着不动 pp 0.002~0.005；电机在蹬 pp 0.149~0.591。

    帧铺在 [now-ago-span, now-ago]。ago>0 用来把帧放进「余振期」里
    （A9 用）：那批帧的 pp 很大（撞击余振 2.19~3.51g），判据必须把它们
    滤掉，否则退不动也会被误判成「电机在动」。

    调用顺序：**先 ff_motor 拨钟、再 feed_imu 灌帧**。判据只取
    t >= t0+BACK_MOTOR_SETTLE_S 的帧，拨钟会把 t0 推到 now 之前，
    先灌帧的话那批帧就落进余振期被滤掉了。
    """
    now = time.time()
    base = 1.021
    out = []
    for i in range(n):
        t = now - ago - span + span * i / max(1, n - 1)
        out.append((t, base + pp * (1.0 if i % 2 else 0.0)))
    h.SH["imu_hist"] = out
    h.SH["imu"] = {"a": out[-1][1], "ax": 0.0, "ay": 0.0, "az": 1.02,
                   "t": now - ago}


# 判据要攒够一整个采样窗才敢判：余振期 BACK_MOTOR_SETTLE_S 之后还要
# BACK_MOTOR_CHECK_S 的 IMU 样本（110Hz → 约 55 帧，门槛 BACK_MOTOR_MIN_N=20）。
# 拨钟必须一次拨够「余振期 + 采样窗」，拨少了合法区间不足 20 帧、判据
# 根本不启动（B4/E1 第一版就是拨 0.35s 只够 13 帧，假失败）。
# 0.80s < BACK_MAX_S=1.2s，撤还没超时，仍在「撤到一半」的位置。
FF_MOTOR = AC.BACK_MOTOR_SETTLE_S + AC.BACK_MOTOR_CHECK_S + 0.05


def ff_motor(h, secs=FF_MOTOR):
    """把后撤起点 t0 往前拨 secs 秒（等价于真的后撤了这么久）。

    判「电机动没动」看的是 elapsed>=BACK_MOTOR_SETTLE_S 之后的 IMU 样本，
    所以测试要能把 t0 往前拨才能跨过余振期；t0/until 一起拨，
    否则 now>=until 会先成立、窗口在量之前就超时了（见 fast_forward）。
    """
    rc = h.a.recover
    if not rc:
        return
    rc["t0"] -= secs
    rc["until"] -= secs
    ff_probe(h, secs)


print("=" * 62)
print("A. 真撞 → 停机 + 进入后撤")
print("=" * 62)

h = Harness()
h.set_pts(open_field_far())
hist, imu = hit()
h.SH["imu_hist"] = hist
h.SH["imu"] = imu
vx, wz = h.tick(ext=(0.20, 0.0), raw=True)
check("A1 撞后当拍停机（不是继续走）", vx == 0.0 and wz == 0.0, "vx=%.3f" % vx)
check("A2 撞后进入后撤", h.a.recover is not None,
      "recover=%s" % (h.a.recover or {}).get("reason"))
check("A3 撞击点被记成 REAL 标记", len(h.a.real_obs) == 1,
      "obs=%d" % len(h.a.real_obs))
check("A4 日志写明撞后后撤", any("后撤" in s for s in h.logs),
      " | ".join(h.logs[-2:]))

# 下一拍：应在后撤（vx<0），而不是回到 ext_cmd 的 +0.20
# A5 曾经失败的原因：真撞触发后立刻按「前向净空」判定收撤 —— 可撞上的
# 东西雷达恰恰看不见，前向读数是空旷的，一拍就撤完了，等于没退。
h.SH["imu_hist"] = []
h.SH["imu"] = {}
vx, wz = h.tick(ext=(0.20, 0.0), raw=True)
check("A5 下一拍在后退而非继续前进", vx < 0.0,
      "vx=%.3f (want %s)" % (vx, AC.BACK_VX))
check("A6 后撤时 wz=0（不空转）", wz == 0.0, "wz=%.3f" % wz)
check("A7 真撞后的后撤不看前向净空（min_s 生效）",
      h.a.recover is not None and h.a.recover["min_s"] >= AC.BACK_HIT_MIN_S,
      "min_s=%s" % (h.a.recover or {}).get("min_s"))
check("A8 未证实退动前不收撤（哪怕前向一路空旷）", h.a.recover is not None
      and not h.a.recover.get("verified"),
      "verified=%s" % (h.a.recover or {}).get("verified"))

# A9：撞上去的冲击余振不能被当成电机出力。撞击峰值 2.19~3.51g，远高于
# 步态 1.469g。做法：把钟拨到「刚过余振期」（elapsed=0.30 ≥ 0.25，判据已
# 启动），再把 60 帧 pp=0.5 的余振帧**全塞进余振期内**（ago=0.10、span=0.25
# → 帧落在 [now-0.35, now-0.10]，而 t0+SETTLE=now-0.05）。
# 这些帧同时满足采样窗（now-t ≤ 0.5），唯一能把它们滤掉的就是余振期那道闸
# —— 去掉它，这 60 帧会全过、pp=0.5 ≥ 0.03，退不动就被误判成「电机在动」。
ff_motor(h, AC.BACK_MOTOR_SETTLE_S + 0.05)
feed_imu(h, 0.5, n=60, span=0.25, ago=0.10)
h.tick(ext=(0.20, 0.0), raw=True)
check("A9 余振期内的冲击尾巴不被当成电机出力",
      h.a.recover is not None and h.a.recover.get("pp") is None
      and not h.a.recover.get("verified"),
      "elapsed=%.2fs pp=%s verified=%s" % (
          time.time() - h.a.recover["t0"], (h.a.recover or {}).get("pp"),
          (h.a.recover or {}).get("verified")))

print()
print("=" * 62)
print("B. 后撤边界：时间到 / 证实退动+前方恢复 / 后向未知")
print("=" * 62)

# ---- B 组新契约：收撤的前提是「证实电机真的在退」，不是「前向净空」----
h = Harness()
h.set_pts(wall_front(0.30))
h.a._enter_recover(time.time(), h._pts, "test", min_s=0.0)
check("B1 手动进入后撤", h.a.recover is not None)
vx, wz = h.tick(ext=(0.20, 0.0), raw=True)
check("B2 前方 0.30m 时继续撤", vx < 0.0, "vx=%.3f" % vx)

# 前向净空恢复，但**还没证实退动**（IMU 断流/余振期未过）→ 不许收撤
h.set_pts(open_field())
vx, wz = h.tick(ext=(0.20, 0.0), raw=True)
check("B3 前向净空恢复但未证实退动 → 仍在撤", h.a.recover is not None,
      "vx=%.3f verified=%s" % (vx, (h.a.recover or {}).get("verified")))

# 跨过余振期 + 喂「电机在蹬」的 IMU（pp 0.30，实测范围 0.149~0.591）
ff_motor(h)                                     # 先拨钟（默认 FF_MOTOR=0.80s）
feed_imu(h, 0.30, n=60, span=0.45)              # 再灌帧
h.tick(ext=(0.20, 0.0), raw=True)
# 注意：判据一旦证实退动，同一拍就会去看前向净空（这里是空旷的）并收撤，
# 所以断言要读 recover_last —— 此刻 h.a.recover 已经是 None 了。
# B4 第一版去读 h.a.recover["pp"] 拿到 None 判成 FAIL，是断言写错、不是判据错
# （同一拍的 B5 PASS 就是证据）。
rl = h.a.recover_last or {}
check("B4 IMU 峰峰值证实电机在出力（>BACK_MOTOR_PP_MIN）",
      bool(rl.get("verified")) and (rl.get("pp") or 0) >= AC.BACK_MOTOR_PP_MIN,
      "verified=%s pp=%s thr=%.3f exit=%s" % (rl.get("verified"), rl.get("pp"),
                                              AC.BACK_MOTOR_PP_MIN,
                                              rl.get("exit")))
# 证实退动 + 前向净空 → 收撤（走的是「证实+净空」出口，不是超时出口）
check("B5 证实退动+前向净空 → 撤完交还控制权",
      h.a.recover is None
      and rl.get("exit") == "verified_front_clear",
      "exit=%s" % rl.get("exit"))
check("B6 交还后回到外部指令", h.tick(ext=(0.20, 0.0), raw=True)[0] > 0.0)

# 时间上限
h2 = Harness()
h2.set_pts(wall_front(0.30))
h2.a._enter_recover(time.time(), h2._pts, "test")
h2.a.recover["until"] = time.time() - 0.01   # 强制超时
vx, wz = h2.tick(ext=(0.20, 0.0), raw=True)
check("B7 撤满时长 → 停止后撤", h2.a.recover is None, "vx=%.3f" % vx)
check("B8 超时收撤计入 recover_done", h2.a.block.get("recover_done", 0) == 1)

# 身后 0.583m 有回波（旧契约判「退不得」，新契约判「未知→慢速退」）
h3 = Harness()
h3.set_pts(blocked_rear())
h3.a._enter_recover(time.time(), h3._pts, "test")
check("B9 身后 0.58m 回波 → 未知慢速退，不被自己的尾巴判死",
      h3.a.recover is not None and h3.a.recover["rear"] == "unknown",
      "rear=%s" % (h3.a.recover or {}).get("rear"))

# 后向未知（身后全是 0.52m 内的自身回波 / 盲区无回波）→ 慢速撤 + 标注
h4 = Harness()
h4.set_pts(cloud([(3.0, 0.0), (-0.40, 0.0), (-0.42, 0.1)]))
h4.a._enter_recover(time.time(), h4._pts, "test")
check("B10 后向未知 → 仍然退（慢速）", h4.a.recover is not None
      and h4.a.recover["rear"] == "unknown",
      "rear=%s" % (h4.a.recover or {}).get("rear"))
vx, wz = h4.tick(ext=(0.20, 0.0), raw=True)
check("B11 后向未知时用慢速", abs(vx) < abs(AC.BACK_VX) + 1e-6,
      "vx=%.3f vs full %.3f" % (vx, AC.BACK_VX))

# 完全没雷达点（盲区）也按未知退，而不是当成空旷
h5 = Harness()
h5._pts = []
h5.sync()
h5.a._enter_recover(time.time(), [], "test")
check("B12 无雷达点 → 后向未知而非净空", h5.a.recover is not None
      and h5.a.recover["rear"] == "unknown",
      "rear=%s" % (h5.a.recover or {}).get("rear"))

# 后向真净空（rm ≥ STANDING_L=0.613）→ 全速退
h6 = Harness()
h6.set_pts(cloud([(3.0, 0.0), (-1.0, 0.0)]))
h6.a._enter_recover(time.time(), h6._pts, "test")
check("B13 后向 ≥0.613m 净空 → 全速退", h6.a.recover is not None
      and h6.a.recover["rear"] == "clear",
      "rear=%s" % (h6.a.recover or {}).get("rear"))

print()
print("=" * 62)
print("E. 退不动（IMU 峰峰值 < BACK_MOTOR_PP_MIN）→ 就地停机 + 前向禁行（可转向）")
print("=" * 62)

# E1 电机没在出力：pp=0.003（实测静息 0.002~0.005），跨过余振期后判退不动。
# 关键回归（用户 m09148）：真机四次后撤远场位移 0.043/0.025/0.022/0.039m
# 全在旧门槛 0.045m 下面 —— 位移尺子把「真退了」判成「退不动」。
# 这里把点云整体后移 4cm（等价于真退了 4cm）却喂静息 IMU：旧判据会放过、
# 新判据照样判退不动；而喂「电机在蹬」的 IMU 时即使位移只有 2cm 也不判。
he = Harness()
he.set_pts(open_field_far())
he.a._enter_recover(time.time(), he._pts, "test")
he.set_pts(shift_pts(open_field_far(), 0.04, 0.0))   # 位移尺子说「退了 4cm」
ff_motor(he)                                    # 先拨钟（默认 FF_MOTOR=0.80s）
feed_imu(he, 0.003, n=60, span=0.45)                # 再灌帧：电机没在出力
he.tick(ext=(0.20, 0.0), raw=True)
check("E1 IMU 静息（pp 0.003）→ 判退不动", he.a.recover is None
      and he.a.block.get("recover_stalled", 0) == 1,
      "stalled=%s logs=%s" % (he.a.block.get("recover_stalled", 0),
                              " | ".join(he.logs[-1:])))
check("E2 退不动当拍停机", he.vel.last[0] == 0.0 and he.vel.last[2] == 0.0,
      "last=%s" % (he.vel.last,))
check("E3 写入前向禁行截止时刻",
      he.a.stall_hold_until > time.time() - 0.5,
      "left=%.2fs" % max(0.0, he.a.stall_hold_until - time.time()))

# E3b 反向回归：位移只有 2cm（旧判据必判「退不动」，四次真机就是这样），
# 但 IMU 说电机在蹬 → 不许判退不动。这正是用户看到的「撞了就停」的原因。
# 断言要同时容忍两种时序：拨钟后 elapsed 在 min_s=0.8 附近抖（单独跑差 2ms
# 没跨过、整份测试里多耗几毫秒就跨过），跨过的那一拍会按前向净空直接收撤、
# recover 变 None。所以结论从「进行中的 rc」或「已退出的 recover_last」取，
# 判据不变：pp ≥ 门槛、verified 为真、绝不能是 stalled 出口。
hr = Harness()
hr.set_pts(open_field_far())
hr.a._enter_recover(time.time(), hr._pts, "test")
hr.set_pts(shift_pts(open_field_far(), 0.02, 0.0))   # 只退了 2cm
ff_motor(hr)                                    # 先拨钟（默认 FF_MOTOR=0.80s）
feed_imu(hr, 0.20, n=60, span=0.45)                 # 再灌帧：电机在蹬
hr.tick(ext=(0.20, 0.0), raw=True)
rcr = hr.a.recover or hr.a.recover_last or {}
check("E3b 位移仅 2cm 但电机在出力 → 不判退不动",
      hr.a.block.get("recover_stalled", 0) == 0
      and bool(rcr.get("verified"))
      and (rcr.get("pp") or 0) >= AC.BACK_MOTOR_PP_MIN
      and rcr.get("exit") != "stalled"
      and not rcr.get("stalled"),
      "verified=%s pp=%s pp_n=%s exit=%s stalled=%s" % (
          rcr.get("verified"), rcr.get("pp"), rcr.get("pp_n"),
          rcr.get("exit"), hr.a.block.get("recover_stalled", 0)))
# E3c 再走几拍跨过 min_s：出口必须是「证实+净空」，不能是 stalled。
# 不能只拍一下 —— E3b 那拍可能已经收撤了（再拍就是撤完之后的事），
# 所以循环到 recover 变 None 为止（上限 5 拍，实际 1~2 拍）。
for _ in range(5):
    if hr.a.recover is None:
        break
    hr.tick(ext=(0.20, 0.0), raw=True)
check("E3c 证实退动后收撤走的是净空出口而非 stalled",
      hr.a.recover is None
      and (hr.a.recover_last or {}).get("exit") == "verified_front_clear",
      "exit=%s" % (hr.a.recover_last or {}).get("exit"))

# E4 禁行期内：前进被清零，但转向保留
vx, wz = he.tick(ext=(0.20, 0.30), raw=True)
check("E4 禁行期内前进被禁", vx == 0.0, "vx=%.3f" % vx)
check("E5 禁行期内转向保留（可转开）", abs(wz) > 0.0, "wz=%.3f" % wz)
check("E6 禁行计入 stall_hold", he.a.block.get("stall_hold", 0) > 0)

# E7 非 raw 模式下禁行同样生效（斥力不许把狗往前拱）
he.a.raw_mode = False
vx, wz = he.tick(ext=(0.20, 0.30), raw=False)
check("E7 非 raw 模式禁行也生效（斥力不能把狗往前拱）", vx == 0.0,
      "vx=%.3f" % vx)

# E8 禁行期过 → 恢复
he.a.stall_hold_until = time.time() - 0.01
vx, wz = he.tick(ext=(0.20, 0.0), raw=True)
check("E8 禁行期过 → 恢复前进", vx > 0.0, "vx=%.3f" % vx)

# E9 IMU 断流（样本不足 BACK_MOTOR_MIN_N）→ 不判退不动，撤满时长为止
hf = Harness()
hf.set_pts(cloud([(0.9, 0.0), (-0.9, 0.0), (0.8, 0.3)]))
hf.a._enter_recover(time.time(), hf._pts, "test")
hf.SH["imu_hist"] = []                       # IMU 断流
hf.tick(ext=(0.20, 0.0), raw=True)
ff_motor(hf, AC.BACK_MOTOR_SETTLE_S + 0.10)
hf.tick(ext=(0.20, 0.0), raw=True)
check("E9 IMU 断流 → 不误判退不动（承认未知）",
      hf.a.recover is not None
      and hf.a.block.get("recover_stalled", 0) == 0,
      "recover=%s stalled=%s" % (hf.a.recover is not None,
                                 hf.a.block.get("recover_stalled", 0)))

# E10 IMU 样本偏少（在线但稀，n=10 < BACK_MOTOR_MIN_N）→ 同样承认未知
hg = Harness()
hg.set_pts(open_field_far())
hg.a._enter_recover(time.time(), hg._pts, "test")
ff_motor(hg)                                    # 先拨钟（默认 FF_MOTOR=0.80s）
feed_imu(hg, 0.003, n=10, span=0.45)                # 再灌帧（只有 10 帧）
hg.tick(ext=(0.20, 0.0), raw=True)
check("E10 IMU 样本不足 20 帧 → 承认未知不判",
      hg.a.recover is not None
      and hg.a.block.get("recover_stalled", 0) == 0,
      "n=%s stalled=%s" % ((hg.a.recover or {}).get("pp_n"),
                           hg.a.block.get("recover_stalled", 0)))

print()
print("=" * 62)
print("C. 顶死探测：命令在动、机身没挪也没转")
print("=" * 62)

h = Harness()
h.set_pts(open_field())
# 连续喂 ext=0.20 但位姿不动，且用 stale 让 L0 早退不行 —— 用 raw 直通
# 走完一整个观察窗
n = 0
while n < 80 and h.a.recover is None:
    h.move_to(0.0, 0.0, 0.0)          # 机身纹丝不动
    h.tick(ext=(0.20, 0.0), raw=True)
    n += 1
    time.sleep(0.021)                 # 模拟 20Hz 节奏，让 STUCK_WINDOW_S 能过
check("C1 顶死触发后撤", h.a.recover is not None,
      "ticks=%d reason=%s" % (n, (h.a.recover or {}).get("reason")))

# 正常行走（机身在挪）不该触发
h = Harness()
h.set_pts(open_field())
x = 0.0
trig = False
for i in range(80):
    x += 0.004                        # 0.20m/s × 0.02s
    h.move_to(x, 0.0, 0.0)
    h.tick(ext=(0.20, 0.0), raw=True)
    if h.a.recover:
        trig = True
        break
    time.sleep(0.021)
check("C2 正常行走不误触", not trig, "moved=%.3fm" % x)

# 原地转（yaw 在变）不该触发
h = Harness()
h.set_pts(open_field())
yaw = 0.0
trig = False
for i in range(80):
    yaw += 0.012
    h.move_to(0.0, 0.0, yaw)
    h.tick(ext=(0.0, 0.30), raw=True)
    if h.a.recover:
        trig = True
        break
    time.sleep(0.021)
check("C3 正常旋转不误触", not trig, "yaw=%.2f" % yaw)

# 转不动了（wz 有命令、yaw 不变）→ 该退
h = Harness()
h.set_pts(open_field())
n = 0
while n < 80 and h.a.recover is None:
    h.move_to(0.0, 0.0, 0.0)
    h.tick(ext=(0.0, 0.30), raw=True)
    n += 1
    time.sleep(0.021)
check("C4 转不动 → 触发后撤", h.a.recover is not None,
      "ticks=%d" % n)

print()
print("=" * 62)
print("D. yaw 环绕不误判（±180 边界）")
print("=" * 62)
h = Harness()
h.set_pts(open_field())
yaw = math.radians(179.0)
trig = False
for i in range(60):
    yaw += math.radians(0.5)          # 179° → 跨过 180° 再继续
    h.move_to(0.0, 0.0, yaw)
    h.tick(ext=(0.0, 0.30), raw=True)
    if h.a.recover:
        trig = True
        break
    time.sleep(0.021)
check("D1 跨 ±180° 正常旋转不误触", not trig, "yaw_end=%.1f°" % math.degrees(yaw))

print()
print("=" * 62)
print("%d PASS / %d FAIL" % (len(PASS), len(FAIL)))
if FAIL:
    print("FAILED: " + "; ".join(FAIL))
print("=" * 62)
sys.exit(1 if FAIL else 0)
