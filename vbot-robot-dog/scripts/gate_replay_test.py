"""离线回放测试：不动狗、不耗电，证明两件事。

第一件：**机身几何是量出来的，不是猜的**。
  仿真里注入一个「已知真值」的机身（仿真可以自己定义真值，这不是猜测），
  让 SelfModel 只看点云 + 里程计去学，断言它学出来的半宽/鼻端/角半径
  与注入真值一致。学不出来 = 不及格。

第二件：**每道闸在该触发时真的触发**。
  期望值一律由「学出来的几何」推导，不写死任何机身尺寸。
  上一版测试的期望值来自我猜的 BODY_W=0.34，那是在验证猜测不是验证现实。

教训记录：曾硬编码 SELF_BANDS 角带让测试变绿，实测证明那圈中的是真实障碍。
"""
import math
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "robot_dog", "robot_dog"))
import autonomy_core as AC

# ---- 仿真真值（只在仿真里成立；真机上这些数必须由 SelfModel 量）----
TRUE_BODY = [
    # (x, y, z) 机体系。右前腿 / 左前腿 / 右后腿 / 左后腿 / 鼻端
    (0.22, -0.16, 0.10), (0.22, 0.16, 0.10),
    (-0.24, -0.16, 0.10), (-0.24, 0.16, 0.10),
    (0.30, 0.0, 0.18), (0.28, -0.08, 0.18), (0.28, 0.08, 0.18),
]
TRUE_HALF_W = max(abs(p[1]) for p in TRUE_BODY)
TRUE_NOSE = max(p[0] for p in TRUE_BODY)
TRUE_CORNER = max(math.hypot(p[0], p[1]) for p in TRUE_BODY)


class FakeVel:
    def __init__(self):
        self.last = (0.0, 0.0, 0.0)
        self.n = 0

    def update(self, vx=0.0, vy=0.0, wz=0.0):
        self.last = (vx, vy, wz)
        self.n += 1

    def halt(self, settle=0.0):
        self.last = (0.0, 0.0, 0.0)


def mk(pts):
    return [[x, y, z, math.hypot(x, y)] for x, y, z in pts]


def wall(dist, half=1.2, n=60, z=0.2):
    return [(dist, -half + 2 * half * i / (n - 1), z) for i in range(n)]


def pole(dist, ang, z=0.25):
    return [(dist * math.cos(ang), dist * math.sin(ang), z)]


class Harness:
    def __init__(self):
        self.SH = {"lock": threading.Lock(), "lidar": [], "ts": {},
                   "pose": {"x": 0.0, "y": 0.0, "yaw": 0.0},
                   "locomotion": {"motion": "IDLE"},
                   "bms": {"charging": False}}
        self.vel = FakeVel()
        self.a = AC.Autonomy(self.SH, lambda: self.vel, lambda *x: None)
        self.a.auto = True
        self.a.external = False

    def feed(self, world, pose_x, age=0.05):
        """喂一帧：world 是「第 0 帧时的机体系坐标」，按里程计平移换算。"""
        now = time.time()
        shifted = [(x - pose_x, y, z) for x, y, z in world]
        self.SH["lidar"] = mk(TRUE_BODY + shifted)
        self.SH["ts"]["lidar"] = now - age
        self.SH["pose"]["x"] = pose_x
        self.SH["locomotion"]["motion"] = "WALKING" if pose_x > 0 else "IDLE"
        self.a.sm.feed(self.SH["lidar"], (pose_x, 0.0), pose_x > 0)

    def learn(self, steps=14, step_m=0.02):
        """模拟狗向前平移，让 SelfModel 分离自身/世界并量出轮廓。

        先站着喂 BASE_N 帧量静止噪声底 —— 真机就是这么启动的，
        阈值由实测噪声推出来而不是写死，测试必须照做，否则 base_ready 永远 false。
        """
        world = wall(2.0) + pole(1.4, 0.6) + pole(1.1, -0.7)
        self.a.sm = AC.SelfModel()      # 干净启动，等价真机开机站立
        for _ in range(self.a.sm.BASE_N + 4):
            self.feed(world, 0.0)
        for i in range(steps):
            self.feed(world, (i + 1) * step_m)
        return self.a.sm.stats()

    def tick(self, pts, want=(0.22, 0.0), age=0.05, charging=False, fresh=True,
             body=True):
        now = time.time()
        # body=False：喂「真实狗的腿分布」而不是 5 点仿真机身 ——
        # 官方回退场景用的就是它（腿在 ±60~120°，|y| 0.23~0.35，
        # 实测；仿真机身的腿在 ±36° 会被 md/front 闸正当拦下）。
        self.SH["lidar"] = mk((TRUE_BODY if body else []) + pts)
        self.SH["ts"]["lidar"] = now - age
        self.SH["bms"]["charging"] = charging
        self.a.want = want
        self.a.last_cmd = now
        if fresh:
            # 各用例互相独立：清掉上一条用例留下的盲区记忆与闸计数。
            # 不清的话「近障消失保持零速」会串味到后面每一条用例。
            self.a._near_seen = 0.0
            for k in list(self.a.block):
                self.a.block[k] = 0
        self.a._tick_l0(now)
        return self.vel.last, dict(self.a.block)


def main():
    ok, bad = [], []

    def check(name, cond, detail=""):
        (ok if cond else bad).append(name)
        print("%s %-44s %s" % ("PASS" if cond else "FAIL", name, detail))

    # ========== 第一部分：几何优先实测，量不到回退官方规格 ==========
    # 2026-12-06 起契约变更（用户 m05739「为什么不直接找官方的信息」）：
    # geom() 不再返回 None 把狗锁死 —— 厂家公布的整机尺寸
    # （vbot.cn 站立 613×339mm，见 official_spec.py）是可查的权威事实，
    # 不是拍脑袋的猜测。学出来后仍以实测为准。
    h = Harness()
    g = h.a.geom()
    check("未学习时 geom() 回退官方规格（src=official）",
          bool(g) and g.get("src") == "official"
          and abs(g["half_w"] - 0.1695) < 1e-9
          and abs(g["nose"] - 0.3065) < 1e-9,
          "g=%s" % (g,))
    # 官方回退解除 unlearned 闸：腿用真实狗的分布（±60~120°，
    # |y| 0.23~0.35 > 官方物理半宽 0.1695），panic 不再把狗锁死。
    legs = [(0.05, 0.25, 0.10), (-0.05, 0.30, 0.10),
            (0.05, -0.25, 0.10), (-0.05, -0.30, 0.10),
            (0.0, 0.23, 0.10), (0.0, -0.23, 0.10)]
    v, b = h.tick(wall(4.0) + legs, body=False)
    check("官方回退+真实腿分布 → 允许前进（unlearned 闸解除）",
          v[0] > 0.1 and not b.get("unlearned"),
          "vx=%.3f block=%s" % (v[0], b))
    # 安全性没降：走廊足迹内的真障碍（|y| < 物理半宽，d < PANIC_D）仍硬停。
    v, b = h.tick(wall(4.0) + legs + pole(0.30, 0.0), body=False)
    check("官方回退下走廊内 0.30m 障碍仍硬停", v[0] == 0.0,
          "vx=%.3f" % v[0])

    st = h.learn()
    check("平移后学出自身回波", st["learned"], "self_cells=%d moves=%d"
          % (st["self_cells"], st["moves"]))
    if st["learned"]:
        check("量出的半宽 == 注入真值", abs(st["half_w"] - TRUE_HALF_W) < 0.03,
              "measured=%.3f true=%.3f" % (st["half_w"], TRUE_HALF_W))
        check("量出的鼻端 == 注入真值", abs(st["nose"] - TRUE_NOSE) < 0.03,
              "measured=%.3f true=%.3f" % (st["nose"], TRUE_NOSE))
        check("量出的角半径 == 注入真值", abs(st["corner"] - TRUE_CORNER) < 0.03,
              "measured=%.3f true=%.3f" % (st["corner"], TRUE_CORNER))
        # 关键：世界点绝不能被误判成自身
        check("世界点不被误判为自身",
              not h.a.sm.is_self(1.2, 0.0) and not h.a.sm.is_self(0.9, 0.5))
        check("注入的机身点被认成自身",
              all(h.a.sm.is_self(x, y) for x, y, _ in TRUE_BODY))
    g = h.a.geom()
    if g is None:
        print("\n几何没学出来，后续闸门测试无意义 —— 直接判不及格")
        return 1
    half = g["half_w"] + AC.BODY_MARGIN
    nose = g["nose"]
    corner = g["corner"] + AC.BODY_MARGIN

    # ========== 第二部分：闸门期望值全部由学出的几何推导 ==========
    v, b = h.tick(wall(4.0))
    check("空旷 4m 允许前进", v[0] > 0.1, "vx=%.3f" % v[0])

    d = nose + 0.05                      # 刚好在鼻端之外一点
    v, b = h.tick(wall(d))
    # 契约变更（2026-12-07 10:15 实测连撞 4 次后加的刹车律）：
    # 「离得远就急停」在雷达 3.2Hz（帧间隔 p90=0.597s）下做不到也不该做 ——
    # 那一帧间隔里狗已经走了 0.18m。改成按剩余净空限速：
    #   允许速度 = (前向净空 - 机身前缘) / (雷达帧间隔 + 两级流水)
    # 走到前缘时速度已经降到接近 0，碰到才停。所以这里断言「限速到位」，
    # 不再断言「急停」。
    exp = max(0.0, h.a.front_raw - AC.TOUCH_D) / (
        AC.LIDAR_GAP_FLOOR + AC.REACT_PIPE_S)
    check("墙贴到鼻端外 5cm：按刹车律限速到位", 0.0 < v[0] <= exp + 1e-6,
          "front=%.4f vx=%.3f 允许=%.3f" % (h.a.front_raw, v[0], exp))

    v, b = h.tick(wall(AC.FRONT_STOP_D - 0.05))
    check("正前方低于 FRONT_STOP_D 必须停", v[0] == 0.0 and b.get("front", 0) > 0)

    v, b = h.tick(pole(AC.PANIC_D - 0.05, 0.0), want=(0.22, 0.3))
    # panic 闸只拦前进、转向放行（转向由 turn 闸用 corner 半径单独守）。
    # 旧契约「转向也全停」是死锁来源：狗不动→掩码学不出→官方回退几何→
    # 自己的前腿被判成 panic→wz 也清零→永远学不出。实测 panic 660 拍位移 0.01m。
    check("走廊内极近点 前进停、转向放行", v[0] == 0.0 and abs(v[2]) > 0.0,
          "block=%s" % b)

    # 侧向：机身之外的点不该拦前进（这是「能钻缝」的根据）
    lat_out = half + 0.10
    v, b = h.tick(pole(lat_out, math.pi / 2))
    check("机身半宽之外的侧向点不拦前进", v[0] > 0.1,
          "lat=%.3f half=%.3f vx=%.3f" % (lat_out, half, v[0]))

    # 侧向：机身扫掠半径之内必须停转。
    # 扫掠半径 = 官方角半径（613×339mm → hypot(0.3065,0.1695)=0.350），不加 BODY_MARGIN：
    # BODY_MARGIN=0.10 是我自己拍脑袋的常数（MEMORY.md 铁律第 1 条禁止），
    # 而实测狗自身回波延伸到 r≈0.45（两组对角腿 d=0.437~0.449，方位 +40°/-146°），
    # corner+0.10=0.450 恰好压在自己腿上 → 转向被自己的腿每拍拦死（turn 拦 3098 拍）。
    # 物理上旋转只扫到 corner 半径，圈外的点转不到。
    turn_lim = g["corner"]
    v, b = h.tick(pole(turn_lim - 0.04, math.radians(80)), want=(0.0, 0.5))
    check("扫掠半径内的侧向点必须停转", v[2] == 0.0 and b.get("turn", 0) > 0,
          "d=%.3f lim=%.3f" % (turn_lim - 0.04, turn_lim))
    v, b = h.tick(pole(turn_lim + 0.06, math.radians(80)), want=(0.0, 0.5))
    check("扫掠半径外的侧向点不拦转向", v[2] > 0.0 and b.get("turn", 0) == 0,
          "d=%.3f lim=%.3f" % (turn_lim + 0.06, turn_lim))

    v, b = h.tick(wall(4.0), age=2.0)
    check("雷达过期必须停", b.get("stale", 0) > 0)

    v, b = h.tick(wall(4.0), charging=True)
    check("充电中必须停", b.get("charge", 0) > 0)

    # 契约变更（用户 m08955「安全范围太大，只要不碰到狗就行」）：
    # 视觉否决不再清零 vx —— 实测 veto 每 6s 否决一次（nearest_m<0.35），
    # 加上清零 vx 狗一步都迈不出。视觉只当线索，物理防线是真撞检测。
    # 这里只断言「否决被记到」，不再断言停机。
    h.a.set_veto(5.0, "glass", {})
    v, b = h.tick(wall(4.0))
    check("视觉否决只记账、不再拦停（m08955）", b.get("veto", 0) > 0,
          "vx=%.3f veto=%s" % (v[0], b.get("veto")))
    h.a.clear_veto()

    # 盲区：先看到近墙，再让它消失
    h.tick(wall(nose + 0.03))
    v, b = h.tick(wall(6.0), fresh=False)   # 这一条必须保留上一条的近障记忆
    check("近障消失后保持零速", v[0] == 0.0 and b.get("blind", 0) > 0)

    # 走廊：细杆在正中 vs 在两侧。期望值由当前闸门推导（用户 m08955 收窄后
    # FRONT_STOP_D = TOUCH_D+TOUCH_MARGIN = 0.35）：正中杆必须落在触碰边界内才拦，
    # 落在边界外就该照常前进 —— 原来那条写的是 nose+0.30=0.61m，那是旧闸门
    # （FRONT_STOP_D=0.75）的契约，收窄后 0.61m 本来就不该停。
    v, b = h.tick(pole(AC.TOUCH_D + AC.TOUCH_MARGIN - 0.02, 0.0))
    check("走廊正中细杆（触碰边界内）必须停", v[0] == 0.0,
          "d=%.3f lim=%.3f" % (AC.TOUCH_D + AC.TOUCH_MARGIN - 0.02,
                               AC.FRONT_STOP_D))
    v, b = h.tick(pole(AC.FRONT_STOP_D + 0.10, 0.0))
    exp2 = max(0.0, AC.FRONT_STOP_D + 0.10 - AC.TOUCH_D) / (
        AC.LIDAR_GAP_FLOOR + AC.REACT_PIPE_S)
    check("走廊正中细杆（触碰边界外）按刹车律限速、不拦停",
          0.0 < v[0] <= exp2 + 1e-6 and b.get("front", 0) == 0,
          "d=%.3f lim=%.3f vx=%.3f 允许=%.3f" % (
              AC.FRONT_STOP_D + 0.10, AC.FRONT_STOP_D, v[0], exp2))
    v, b = h.tick(pole(0.9, math.atan2(half + 0.12, 0.85)))
    check("走廊外细杆不该拦（能钻缝）", v[0] > 0.1, "vx=%.3f" % v[0])

    # 口子宽度判据由量出的体宽推导
    need = 2 * half
    n = h.a.set_passages([{"ang": 0.0, "width_m": need - 0.06, "height_ok": True}])
    check("窄于量出体宽的口子应被拒", n == 0, "need=%.3f" % need)
    n = h.a.set_passages([{"ang": 0.0, "width_m": need + 0.10, "height_ok": True}])
    check("宽于量出体宽的口子应接受", n == 1)
    n = h.a.set_passages([{"ang": 0.0, "width_m": need + 0.20, "height_ok": False}])
    check("高度不够的矮缝应被拒", n == 0)

    # ========== 第三部分：真撞检测（2026-12-07，用户指令 m07291）==========
    # 扭矩/冲击才算真撞；虚拟雷达障碍不算。基线（实测 /imu_raw）：
    # 静息 1.020g、步态瞬峰 1.469g，阈值 IMU_HIT_G=2.0g。
    h2 = Harness()
    now = time.time()

    def imu_feed(a, ax=0.0, ay=0.0, t=None):
        t = t if t is not None else time.time()
        h2.SH["imu"] = {"a": a, "ax": ax, "ay": ay, "az": 1.0, "t": t}
        h2.SH.setdefault("imu_hist", []).append((t, a))
        h2.SH["imu_hist"] = h2.SH["imu_hist"][-300:]

    # 正常步态包络内（1.47g 瞬峰）：不判撞，照常前进
    # （body=False：真实腿分布。仿真 5 点腿在 ±36° 会被 md/hard 闸
    # 正当拦下——那与撞判定无关，别让它污染本用例。）
    imu_feed(1.47)
    v, b = h2.tick(wall(2.0), want=(0.22, 0.0), body=False)
    check("步态瞬峰 1.47g 不判撞", b.get("real_collision", 0) == 0
          and v[0] > 0.1, "vx=%.3f" % v[0])

    # 冲击 2.5g + 命令前进 → 立即停机并记世界系标记
    imu_feed(2.5, ax=-2.4, ay=0.5)
    v, b = h2.tick(wall(2.0), want=(0.22, 0.0))
    check("2.5g 冲击+命令前进 → 真撞停机",
          b.get("real_collision", 0) == 1 and v[0] == 0.0,
          "b=%s vx=%.3f" % (b.get("real_collision"), v[0]))
    m = h2.a.real_obs[-1] if h2.a.real_obs else {}
    check("撞点落在接触方位 0.30m（前方）",
          abs(m.get("x", 99) - 0.30) < 0.05 and abs(m.get("y", 0)) < 0.15,
          "mark=(%s,%s)" % (m.get("x"), m.get("y")))
    check("撞击冲击值被记录", m.get("a", 0) == 2.5, "a=%s" % m.get("a"))

    # 冷却期内同一冲击不重复计数（数 real_obs 标记数：fresh=True 会
    # 清闸计数，block 数字不可靠；标记是状态，不会被清。）
    imu_feed(2.5, ax=-2.4, ay=0.5)
    n_marks = len(h2.a.real_obs)
    v, b = h2.tick(wall(2.0), want=(0.22, 0.0))
    check("冷却期内不重复计数", len(h2.a.real_obs) == n_marks,
          "marks=%d→%d" % (n_marks, len(h2.a.real_obs)))

    # 站着不动（命令速度 0）时的冲击不算撞（被踢/被压，不是自己撞的）
    import time as _t
    h2.a.coll_cool_until = 0.0
    h2.SH["imu_hist"] = []
    imu_feed(2.5, ax=-2.4, ay=0.5)
    v, b = h2.tick(wall(2.0), want=(0.0, 0.3))
    check("静止中的冲击不判撞（非自主运动）",
          b.get("real_collision", 0) == 0)

    # 雷达看不见的世界（空场）+ 撞击 → 同样停：真撞判据独立于雷达
    h2.a.coll_cool_until = 0.0
    h2.SH["imu_hist"] = []
    imu_feed(2.8, ax=-2.6, ay=-1.0)
    v, b = h2.tick(wall(4.0), want=(0.22, 0.0))
    check("空场+撞击 → 停（撞判据独立于雷达）",
          b.get("real_collision", 0) == 1 and v[0] == 0.0)

    # raw 直通模式下真撞闸仍然生效（用户要的：虚拟闸可关，物理防线不关）
    h3 = Harness()
    h3.a.external = True
    h3.a.raw_mode = True
    h3.a.ext_cmd = (0.20, 0.0)
    h3.SH["imu"] = {"a": 2.6, "ax": -2.5, "ay": 0.3, "az": 0.5,
                    "t": time.time()}
    h3.SH["imu_hist"] = [(time.time(), 2.6)]
    h3.tick(wall(4.0), want=(0.0, 0.0), fresh=False)
    # tick() 里 want 被外部 ext_cmd 覆盖（外部模式读 ext_cmd）
    check("raw 模式 2.6g 冲击 → 仍停机",
          h3.a.block.get("real_collision", 0) >= 1
          and h3.vel.last[0] == 0.0,
          "vx=%.3f rc=%s" % (h3.vel.last[0],
                             h3.a.block.get("real_collision")))
    # raw 模式无冲击 → 照常直通
    h4 = Harness()
    h4.a.external = True
    h4.a.raw_mode = True
    h4.a.ext_cmd = (0.20, 0.0)
    h4.SH["imu"] = {"a": 1.02, "ax": 0.0, "ay": 0.0, "az": 1.02,
                    "t": time.time()}
    h4.SH["imu_hist"] = [(time.time(), 1.02)]
    h4.tick(wall(4.0), want=(0.0, 0.0), fresh=False)
    check("raw 模式无冲击 → 直通不变",
          abs(h4.vel.last[0] - 0.20) < 1e-6,
          "vx=%.3f" % h4.vel.last[0])

    print("\n%d PASS / %d FAIL" % (len(ok), len(bad)))
    for n in bad:
        print("FAILED:", n)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())