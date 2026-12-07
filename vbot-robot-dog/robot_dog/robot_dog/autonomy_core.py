"""狗身上的自主核心：L0 反射避障（20Hz）+ L1 探索巡逻（5Hz）。

为什么必须在狗进程内：
  * 雷达点已经在 SH["lidar"] 里（常驻流推来的），直读内存，一拍 <1ms；
    走 HTTP 读状态要 0.06s，走 WiFi 要 5~16s，都进不了 20Hz 的环。
  * /vel_cmd 是流式契约，发布线程一直重复最后一条速度。控制端死了狗会一直走，
    所以失联保护必须和发布器在同一进程。

坐标约定：
  * 雷达/机体系 +X = 正前方（实测：yaw≈1.4rad 时狗沿世界 +Y 走，扇区0净空随之增大）
  * range < SELF_R 的点全是狗自己的头和腿，必须剔除（900 点里有 232 个）
  * 避障一律用机体系，不用 map 系位姿 —— SLAM operation_mode=1 纯里程计、
    num_keyframes=0，实测位移和雷达尺子对不上。map 系只用于覆盖率记账。
"""
from __future__ import annotations

import collections
import math
import threading
import time

import official_spec      # 厂家公布尺寸（vbot.cn 基础参数，含出处），几何回退用

SELF_R = 0.52          # 【只用于 L1 扇区打分】远场干净度，绝不用于安全闸
SELF_HARD_R = 0.20     # 【安全闸用】雷达原点到狗鼻端还没测，先保守留 0.20m
                       # 教训：曾把 SELF_R 抬到 0.52 并用在安全闸上，结果
                       #   ① HARD_D=0.35 / front<0.50 全在盲区内 → 两道闸永不触发
                       #   ② 墙进 0.52m 后从点云消失 → front=9.9 → 反而满速撞上去
                       # 而且视觉实测正前方 0.3~0.4m 真有办公椅脚，那不是杂散点。
FRONT_NTH = 3          # 只用于 L1 打分的抗杂散；安全闸一律用最小值
NEAR_R = 1.20          # 斥力作用半径
# ---- 触碰边界（用户指令 2026-12-07：安全范围太大，只要不碰到狗就行）----
# 原来的闸 FRONT_STOP_D=0.75 / HARD_D=0.60 / PANIC_D=0.40 是机身尺寸的 2 倍多，
# 实测后果：前方 0.43m 有把椅子（front_n=114 个点）就被 front 闸每拍拦死，
# 狗 30s 位移 0.02m、原地扭。雷达看得见的墙厂商栈自己会拒走，雷达看不见的
# 线才会真绊 —— 那种情况靠 IMU 冲击 + 电机顶死检测兜底，不靠「离得远就停」。
#
# TOUCH_D 不是拍脑袋的数：雷达原点到狗鼻的最坏距离，厂家公布站立长度
# 613mm 的一半（official_spec.NOSE_WORST，有出处）。闸门只留 4cm 策略余量。
TOUCH_D = official_spec.NOSE_WORST      # 0.3065 机身前缘（雷达原点→狗鼻）
TOUCH_MARGIN = 0.04                     # 策略余量（不是物理量）
HARD_D = TOUCH_D + TOUCH_MARGIN         # 全向硬停：0.35（必须 > SELF_HARD_R）
FRONT_STOP_D = TOUCH_D + TOUCH_MARGIN   # 正前方禁前进：0.35
PANIC_D = TOUCH_D                       # 足迹内极近点：0.31（= 鼻尖，碰到才算）
# 雷达帧间隔实测 p90=0.597s（scripts\lidar_rate.py，3.2Hz，max 0.992s）。
# 只留 4cm 余量为什么不够 —— 实测（2026-12-07 10:15）：收窄闸门后狗以
# 0.3m/s 连撞 4 次（IMU 2.15g / 3.69g）。雷达 0.6s 才来一帧，这一帧间隔里
# 狗已经走了 0.18m，4cm 余量在物理上不可能兜住。所以除了硬停边界，还必须
# 按「剩余净空 / 反应时间」限速，让它走到前缘时速度已经降到接近 0。
LIDAR_GAP_FLOOR = 0.60   # 实测 p90（scripts\lidar_rate.py）；在线量更小就用在线值
REACT_PIPE_S = 0.10      # L0 20Hz + 速度线程 20Hz 两级流水（各 0.05s）
BLIND_HOLD_S = 1.50    # 近距障碍突然消失（进盲区/丢帧）时保持零速的时长
SAFE_MIN = 0.45        # L1 候选扇区最小净空（放宽到机身前缘外一点，别把通路全筛掉）
SLOW_D = 0.60          # 低于此净空减速
# ---- 狗体几何：一律由 SelfModel 在线量出来，不写死 ----
# 教训：曾硬编码 SELF_BANDS 角带 + BODY_W=0.34 + LIDAR_TO_NOSE=0.25。
# 实测证明近场簇会随狗转向换角度 —— 硬编码角带圈中的是真实障碍，
# 把它当自身回波屏蔽 = 主动对真墙致盲。物理尺寸必须测，不能猜。
BODY_MARGIN = 0.10     # 单侧安全余量 m（这是策略选择，不是物理猜测）
CORRIDOR_LOOK = 1.10   # 前视走廊长度 m（策略）
PASS_TTL_S = 12.0      # 视觉给的「口子」有效期，过期作废
DEADMAN_S = 0.60       # 自主模式失联零速（L1 5Hz 在喂，正常永不触发）
EXT_DEADMAN_S = 1.20   # 外部控速失联零速（笔记本经 WiFi 单程 1.3s，0.6s 喂不上）
STALE_S = 1.00         # 雷达过期零速
NSECT = 12
GRID_RES = 0.25        # 覆盖栅格边长 m
CRUISE = 0.22          # 巡航速度 m/s
MAX_VX = 0.30
MAX_WZ = 0.60
K_REP_X = 0.10         # 斥力对 vx 的增益
K_REP_W = 0.35         # 斥力对 wz 的增益
# ---- 真撞检测（2026-12-07，用户指令：扭矩/冲击才算真撞）----
# 基线实测（/imu_raw 单位 g）：静息 |a|=1.020±0.002；正常步态 p90=1.021、
# 瞬峰 1.469（footfall 冲击）。2.0g 只能来自撞击/绊倒 —— 步态包络之上留
# 0.5g 余量。虚拟雷达障碍（线、细杆、厂商栈看不见的低物）不产生冲击：
# 看见了不等于撞了，撞了才算撞。
IMU_HIT_G = 2.0        # 真撞冲击阈值（g）
COLL_ARM_VX = 0.05     # 命令前进低于此速不武装判定（站着不动不谈撞）
COLL_COOLDOWN_S = 2.0  # 一次撞击后的冷却，防同一冲击重复计数
COLL_MARK_TTL = 600.0  # 真实障碍标记存活时长（世界系，10 分钟）
REAL_MARK_D = 0.30     # 撞击点标记在接触方位多远（雷达原点→接触面估计）
# ---- 撞后/顶死恢复：后撤（2026-12-07，用户指令）----
# 「撞了之后应该往后退，而不是继续原地走动/空转 —— 已经转不动了，
#  只能往后退」。停是第一步，退开才是脱困。后撤本身也要安全：
# 先看后向净空，退不完（时间/净空）就交还控制权给上层重规划。
BACK_VX = -0.12        # 后撤速度 m/s（慢而稳，撞后不冒进）
BACK_VX_SLOW = -0.06   # 后向净空未知时的慢速后撤（IMU 兜底）
BACK_MAX_S = 1.2       # 单次后撤最长时长（≈14cm）
BACK_HIT_MIN_S = 0.8   # 真撞触发：至少撤这么久，不看前向净空（雷达看不见撞上的东西）
BACK_MIN_S = 0.4       # 顶死触发：至少撤这么久，之后才允许按前向净空提前收
BACK_FRONT_CLEAR = 0.35  # 前向净空恢复到此值即停撤（= 触碰边界 HARD_D，撤到不碰为止）
# 后向「可放心退」的判据只来自两样可查/可测的东西，不拍脑袋：
#   ① 厂家公布的站立长度 STANDING_L=0.613m（official_spec，有出处）。
#      雷达相对机身的偏移厂家没给 → 尾部离雷达最坏可达整机身长 0.613m。
#   ② 实测：身后 ±150~180°、0.45~0.55m 常年有自身回波（尾/后腿）。
# 于是身后 r>0.52(SELF_R) 的最近回波 rm 分三档：
#   rm ≥ 0.613  → 尾巴无论如何碰不到它 → 「可见净空」全速退
#   0.52 < rm < 0.613 → 可能是尾巴自己也可能是墙 → 「未知」慢速退 + 退不动检测兜底
#   没有 r>0.52 的点（全是自身回波，或背后 110° 盲区无回波）→ 「未知」同上
# 关键：0.52~0.613 这一档**不能**判成「退不得」—— 实测那正是尾巴自己的位置，
# 判死就等于被自己的尾巴卡在原地（第一版就是这么写的，被 B7 抓出来）。
BACK_REAR_SELF_R = SELF_R                 # 这个半径内一律当狗自己（实测 900 点里全是头和腿）
BACK_REAR_CLEAR_R = official_spec.STANDING_L   # 0.613m：尾巴最坏情况离雷达这么远
# ---- 「电机到底动没动」怎么判（用户 2026-12-07 指令：看电机，别看那点位移）----
# 第一版用雷达远场 ICP 位移 < 0.045m 判「退不动」。真机四次后撤实测位移
#   0.043 / 0.025 / 0.022 / 0.039 m —— 全部落在门槛下面 2~23mm，**四次全被
#   误判成退不动**，于是每次撞完都「就地停机 + 前向禁行 2s」，用户看到的
#   就是「撞了就停，也不往后退」。
# 根子：慢速后撤 BACK_VX_SLOW=0.06m/s × 1.0s 窗，扣掉加减速实际只有 2~4cm，
#   而门槛是照静止噪声底（24 帧 ICP max 0.0348）加 30% 定的 —— 尺子（1.75Hz
#   雷达、cm 级噪声）比被量的东西（2~4cm 位移）还粗。
#
# 换成电机自己的信号：IMU |a| 峰峰值。实测（scripts\motor_stuck_probe.py，
# 0.5s 窗，静息 13 个窗口 / 电机在蹬 11 个窗口）：
#   停着不动（不发令）  pp 0.002 ~ 0.005   |a| 1.022~1.024
#   发令、电机在蹬      pp 0.149 ~ 0.591   |a| 1.064~1.422
# 中间差 30 倍，且 IMU 110Hz（比雷达快 63 倍）—— 这才是「电机动没动」的读数。
# 取 0.03：高于静息实测最大 6 倍、低于电机在动实测最小 5 倍。
# 诚实交代：这两个区间来自一次 40s 采集（13+11 个窗口），不是大样本。
# 两种误判的方向都偏安全：误判「退不动」= 提前停机交重规划（保守）；
# 漏判「退不动」= 再顶到 BACK_MAX_S=1.2s 超时收撤，且 IMU 真撞检测全程兜底。
BACK_MOTOR_PP_MIN = 0.03     # IMU 峰峰值低于此 = 电机没在出力（静息实测 0.002~0.005）
BACK_MOTOR_CHECK_S = 0.5     # 攒这么久的 IMU 样本再判（110Hz → 约 55 帧）
BACK_MOTOR_MIN_N = 20        # 窗口内至少这么多帧才敢判（IMU 断流时承认未知）
# 撞上去的冲击会在 IMU 上留下一段余振，它不是电机出力。判「电机动没动」前
# 先等这段余振过去。0.25s 是策略值、**没有实测依据**（真机上撞击余振多长没量过）。
# 两个方向都有界：等太短 → 余振被当成电机出力 → 误判「退得动」，后果是撤满
# BACK_MAX_S=1.2s 超时收撤（和「未知」路径一样，不是新风险）；
# 等太长 → 判决来得晚，少撤几厘米。撤满时长 1.2s 里留 0.45s 余量。
BACK_MOTOR_SETTLE_S = 0.25
# 远场 ICP 位移**只留档、不裁决**：它量的是「退了几厘米」，对判「电机动不动」
# 不可靠，但作为 recover_last 里的实测记录有诊断价值（真退了多少一目了然）。
BACK_FAR_R = 1.2             # 只用这个距离之外的点（避开自身回波与近场抖动）
BACK_STALL_CHECK_S = 1.0     # 攒参考帧后隔这么久记一次位移
# 退不动之后的前向禁行时长。取 2.0s 的理由（策略选择，不是物理猜测）：
#   · 顶死窗口 STUCK_WINDOW_S=1.6s 是一整轮「命令在动、机身没挪」的量级，
#     禁行时长要盖过它，否则重规划刚发出又撞回同一个位置；
#   · L1 是 5Hz，2.0s 够 L1 跑 10 拍、重选一个扇区（不必等它睡着）。
# 禁行期间**只禁前进、允许转向**：原地转开是新方向的前提，若连转向一起禁
# 就退化成「卡死等救援」—— 用户 m07603 要的是脱困，不是等。
BACK_STALL_HOLD_S = 2.0
STUCK_WINDOW_S = 1.6   # 顶死观察窗：命令在动、机身没挪的持续时长
STUCK_CMD_VX = 0.05    # 视为「命令在动」的线速度门槛
STUCK_CMD_WZ = 0.15    # 视为「命令在动」的角速度门槛
STUCK_MOVE_M = 0.02    # 窗口内位移低于此 = 顶死（死区，滤掉步态微抖）
STUCK_YAW_DEG = 6.0    # 窗口内朝向变化低于此 = 转不动


def _clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


class SelfModel:
    """在线量出「哪些近距点是狗自己」以及机身真实轮廓。零硬编码。

    原理：狗平移时，世界点在机体系里按位移整体挪动，自身回波纹丝不动。
    对比两帧就能分开 —— 不需要原地转，不需要预先知道机身尺寸。

    极坐标分格（角度 2° × 距离 2cm）。一个格子只有在
    「狗确实动了 >= MOVE_MIN，而该格子的点仍在原处」时才记一次自身证据；
    反过来「狗动了、格子空了或换了距离」记一次世界证据。
    证据够了才认定，避免站着不动时把墙误判成自己。

    机身轮廓直接从认定的自身点量：
      half_w = 自身点最大 |y|，nose = 自身点最大 x，
      corner = 自身点最大半径（原地旋转的扫掠半径）。
    """
    A_BIN = 2.0            # 角度格 deg
    D_BIN = 0.02           # 距离格 m
    MOVE_MIN = 0.03        # 认定「狗动了」的最小平移 m（下限；实际阈值由静止噪声实测抬高）
    BASE_N = 20            # 采这么多静止帧来量噪声底
    BASE_K = 2.0           # 阈值 = 静止噪声 p90 × 这个倍数
    NEED = 3               # 认定自身所需的独立证据次数
    LEARN_R = 0.80         # 只在这个半径内学习（远场不可能是自己）

    def __init__(self):
        self.lock = threading.RLock()
        self.self_ev = {}      # cell -> 自身证据计数
        self.world_ev = {}     # cell -> 世界证据计数
        self.known = set()     # 已认定的自身格
        self.prev = None       # (pose_xy, {cell: d})
        self.half_w = None
        self.nose = None
        self.corner = None
        self.frames = 0
        self.moves = 0
        self.rejected = 0        # 位姿说动了但雷达不认 → 拒绝学习的次数
        self.last_shift = 0.0
        self.last_pose_move = 0.0
        # 静止噪声底：开机站立时实测，阈值由它推出来，不写死。
        # 实测 ICP 尺子在静止时仍有 0.0044~0.048m 残差（雷达抖动 + stride26 抽样），
        # 固定 0.03 会把 4/24 静止帧误判成移动，进而把真实障碍学成自身。
        self.base = []
        self.move_min = self.MOVE_MIN
        self.base_ready = False
        self.rest_mins = []
        self.rest_floor = None
        self.safe_floor = None

    @staticmethod
    def cell(x, y):
        a = math.degrees(math.atan2(y, x))
        d = math.hypot(x, y)
        return (int(a // SelfModel.A_BIN), int(d // SelfModel.D_BIN))

    def feed(self, pts, pose, moving=False):
        """每帧喂一次。

        moving 来自固件 locomotion.motion（不是 IDLE 才算在走）。
        **必须同时有「远场点确实整体挪了」的雷达自证**才认这次位移 ——
        实测教训：狗站着不动时 SLAM 位姿会抖 3cm+，若只信位姿就会把真实障碍
        当成自身回波学进去（曾量出 half_w=0.78m 这种荒唐值），等于对真墙致盲。
        """
        cur = {}
        far = []
        for p in pts:
            if not isinstance(p, (list, tuple)) or len(p) < 2:
                continue
            x, y = float(p[0]), float(p[1])
            d = math.hypot(x, y)
            if self.LEARN_R <= d < 6.0:
                if len(far) < 400:
                    far.append((x, y))
                continue
            if d >= self.LEARN_R or d < 0.05:
                continue
            c = self.cell(x, y)
            if c not in cur or d < cur[c]:
                cur[c] = d
        far = far[::max(1, len(far) // 60)]     # 降采样，控制在 ~60 点
        with self.lock:
            self.frames += 1
            px, py = (pose or (0.0, 0.0))[:2]
            if self.prev is not None:
                ppx, ppy, pmap, pfar = self.prev
                moved = math.hypot(px - ppx, py - ppy)
                # 雷达自证：远场点的整体位移。站着不动时应≈0。
                # **只取平移量，不含旋转**（实测教训）：
                # 巡逻时狗 23s 只转了 5.2°、平移 0.02m，用「平移+旋转折算」判移动
                # 会把它当成"动了"——可原地旋转时，贴在身边的椅面在机身系里
                # 距离几乎不变（转的是角度格，距离没变），于是被逐格判成自身，
                # 量出 half_w=0.518（官方 0.1695）。类自己的文档写的就是
                # 「狗平移时世界点挪动、自身点不动」，这里必须与之一致。
                shift, _rot = self._far_shift_parts(pfar, far)
                self.last_shift = round(shift, 4)
                self.last_pose_move = round(moved, 4)
                # 判「真的动了」只以雷达远场整体位移为准。
                # 不再拿 SLAM 位姿做一致性校验：实测爬行时雷达自证挪了 6.3cm，
                # 位姿只报 0.7cm（operation_mode=1 / num_keyframes=0，位姿本就不跟走），
                # 那条校验会把真实移动全部否掉 —— 125 帧只认出 2 次，机身永远量不出来。
                # 静止防误判由雷达自己保证：实测站着不动时近场点 100% 冻结、远场位移≈0。
                # 远场取 ~60 点的中位数，个别行人走动不会带偏。
                real_move = shift >= self.move_min
                # 静止噪声底：只在固件报 IDLE 且位姿几乎没动时采样
                if (not self.base_ready and not moving
                        and moved < 0.02 and shift >= 0.0):
                    self.base.append(shift)
                    # 站立时「最近的那个点」是多少 —— 这是实测出来的安全地板。
                    # 狗站着没撞到任何东西，说明此刻所有回波（含自己的腿）
                    # 都是安全距离。之后只要不比这个地板更近，就没有新危险。
                    # 腿会摆动，所以地板要减去实测的摆动幅度，不能拍脑袋定。
                    if cur:
                        self.rest_mins.append(min(cur.values()))
                    if len(self.base) >= self.BASE_N:
                        b = sorted(self.base)
                        p90 = b[int(len(b) * 0.9)]
                        self.move_min = max(self.MOVE_MIN, self.BASE_K * p90)
                        if len(self.rest_mins) >= 8:
                            r = sorted(self.rest_mins)
                            lo = r[int(len(r) * 0.1)]
                            hi = r[int(len(r) * 0.9)]
                            self.rest_floor = r[0]
                            self.safe_floor = max(0.05, r[0] - 2.0 * (hi - lo))
                        self.base_ready = True
                        # 噪声底没过完之前学到的东西一律作废
                        self.self_ev.clear()
                        self.world_ev.clear()
                        self.known.clear()
                        self.moves = 0
                if not real_move and moved >= self.move_min:
                    self.rejected += 1   # 位姿说动了、雷达不认 → 以雷达为准
                # 累计位移够一次比较就行 —— 单帧位移可能只有 1cm（4.9Hz × 0.05m/s），
                # 要求「每帧都动够」会导致永远学不出来。
                if real_move and self.base_ready:
                    self.moves += 1
                    # 狗动了：还在原处的 = 自身；消失/变距的 = 世界
                    for c, d in pmap.items():
                        nd = cur.get(c)
                        if nd is not None and abs(nd - d) <= self.D_BIN:
                            self.self_ev[c] = self.self_ev.get(c, 0) + 1
                            self.world_ev.pop(c, None)
                        else:
                            self.world_ev[c] = self.world_ev.get(c, 0) + 1
                            self.self_ev.pop(c, None)
                    for c, d in cur.items():
                        if c not in pmap:
                            self.world_ev[c] = self.world_ev.get(c, 0) + 1
                    self.known = {c for c, n in self.self_ev.items()
                                  if n >= self.NEED}
                    self._measure(cur)
                    self.prev = (px, py, cur, far)   # 比较过才换参考帧
            else:
                self.prev = (px, py, cur, far)

    @staticmethod
    def _far_shift_parts(a, b):
        """2D ICP：把 b 帧刚体对齐到 a 帧，返回 (平移量 m, 转角 rad)。

        原实现取「两帧远场点最近邻距离的中位数」——那是错的：
        雷达 stride=26 抽样（6500 抽 900），点本来就稀疏，
        最近邻距离主要反映抽样间隔而不是位移。
        实测静止 30 帧：中位数 0.0508m > MOVE_MIN(0.03)，24/30 帧被误判成在动，
        于是把真实障碍学成自身回波，量出 half_w=0.544（狗宽 1.09m，荒谬）。

        改为 2D ICP：静止时两帧是同一批点，解出的平移/旋转都≈0，尺子才归零。
        用中位数截断剔除离群配对（走动的人、新出现/消失的点）。

        拆成「平移」「转角」两份返回，是因为**学习自身回波只能认平移**：
        见 feed() 里的实测教训。
        """
        if not a or not b or len(a) < 6 or len(b) < 6:
            return 0.0, 0.0
        pts = list(b)
        tx = ty = 0.0
        ang = 0.0
        for _ in range(6):
            pairs = []
            for x, y in pts:
                best, bu, bv = 1e9, None, None
                for u, v in a:
                    d = (x - u) * (x - u) + (y - v) * (y - v)
                    if d < best:
                        best, bu, bv = d, u, v
                if bu is not None:
                    pairs.append((x, y, bu, bv, math.sqrt(best)))
            if len(pairs) < 6:
                return 0.0, 0.0
            ds = sorted(p[4] for p in pairs)
            cut = max(0.02, ds[len(ds) // 2] * 2.0)
            pairs = [p for p in pairs if p[4] <= cut]
            if len(pairs) < 6:
                return 0.0, 0.0
            n = float(len(pairs))
            cbx = sum(p[0] for p in pairs) / n
            cby = sum(p[1] for p in pairs) / n
            cax = sum(p[2] for p in pairs) / n
            cay = sum(p[3] for p in pairs) / n
            h00 = h01 = h10 = h11 = 0.0
            for x, y, u, v, _d in pairs:
                bx, by = x - cbx, y - cby
                ax, ay = u - cax, v - cay
                h00 += bx * ax
                h01 += bx * ay
                h10 += by * ax
                h11 += by * ay
            da = math.atan2(h01 - h10, h00 + h11)
            ca, sa = math.cos(da), math.sin(da)
            dt_x = cax - (ca * cbx - sa * cby)
            dt_y = cay - (sa * cbx + ca * cby)
            pts = [(ca * x - sa * y + dt_x, sa * x + ca * y + dt_y)
                   for x, y in pts]
            tx += dt_x
            ty += dt_y
            ang += da
            if math.hypot(dt_x, dt_y) < 1e-4 and abs(da) < 1e-4:
                break
        return math.hypot(tx, ty), abs(ang)

    @staticmethod
    def _far_shift(a, b):
        """用雷达自己当尺子量刚体位移，不信 SLAM 位姿。

        返回「平移 + 旋转折算成的位移」，供后撤退动自证等**只看是否挪动**
        的场合使用（旋转也要算进去：远处点转一点就挪很多）。

        **学习自身回波不能用这个值** —— 必须只用平移，见 _far_shift_parts
        与 feed() 的实测教训。
        """
        t, ang = SelfModel._far_shift_parts(a, b)
        if t == 0.0 and ang == 0.0:
            return 0.0
        rmed = sorted(math.hypot(x, y) for x, y in (a or []))
        r = rmed[len(rmed) // 2] if rmed else 0.0
        return t + ang * r

    def _measure(self, cur):
        """从已认定的自身点量机身轮廓。量不到就保持 None，绝不填猜测值。"""
        xs, ys, rs = [], [], []
        for c in self.known:
            d = cur.get(c)
            if d is None:
                continue
            ang = math.radians((c[0] + 0.5) * self.A_BIN)
            xs.append(d * math.cos(ang))
            ys.append(abs(d * math.sin(ang)))
            rs.append(d)
        if len(rs) >= 6:
            self.half_w = max(ys)
            self.nose = max(xs)
            self.corner = max(rs)

    def is_self(self, x, y):
        with self.lock:
            return self.cell(x, y) in self.known

    @property
    def ready(self):
        with self.lock:
            return self.half_w is not None

    def stats(self):
        with self.lock:
            return {"learned": self.ready, "self_cells": len(self.known),
                    "frames": self.frames, "moves": self.moves,
                    "rejected": self.rejected,
                    "far_shift": self.last_shift,
                    "move_min": round(self.move_min, 4),
                    "base_ready": self.base_ready,
                    "base_n": len(self.base),
                    "pose_move": self.last_pose_move,
                    "half_w": self.half_w, "nose": self.nose,
                    "corner": self.corner}


class Autonomy:
    def __init__(self, sh, vel_get, log=print):
        self.SH = sh
        self.vel_get = vel_get      # callable -> VelocityDriver or None
        self.log = log
        self.lock = threading.RLock()
        # ---- 机身几何：在线量，不硬编码 ----
        self.sm = SelfModel()
        self.calib = None           # 标定进度 dict，None=没在标定
        # ---- 期望速度（L1 写，L0 读）----
        self.want = (0.0, 0.0)
        self.last_cmd = 0.0         # 外部 /api/vel 最后一次指令时刻
        self.external = False       # True=外部直接控速，L1 让位
        # 外部原始指令（/api/vel 写）。self.out 是 L0 叠加斥力后的「输出」，
        # 把输出当输入回喂会让斥力逐拍复利（审计实测 24 拍 vx=0.22→0、
        # wz=0→-0.6，原地打转）。输入/输出必须分开。
        self.ext_cmd = (0.0, 0.0)
        # 充电闸人工旁路（/api/vel override_charge=true 设置，vel/stop 清除）。
        self.charge_override = False
        # raw 直通（/api/vel raw=true 设置）：外部指令绕过 L0 全部门控
        # （front/hard/panic/turn/走廊），只保留失联闸+雷达过期闸。
        # 碰撞安全由控制脚本自己的判据接管（exit_slot：槽宽+前停+无进展，
        # 带步态自体遮蔽）。用户指令 2026-12-06「把安全策略绕过去或者关掉」。
        self.raw_mode = False
        # ---- 运行状态 ----
        self.auto = False
        self.goal = None            # (x,y) map 系，GPT 给的目标
        self.goal_src = ""
        self.visited = set()
        self.grid = {}              # (ix,iy) -> 1 free / 2 occupied
        self.ticks_l0 = 0
        # 频率用滑动窗口算，不用「自启动以来」——后者跨 start/stop 会把旧计数
        # 除以新的起点，实测曾报出 39219Hz 这种假数。
        self._t0win = collections.deque(maxlen=48)
        self._gaps = collections.deque(maxlen=64)   # 实测雷达帧间隔
        self._last_lt = 0.0
        self._last_new = time.time()
        self._t1win = collections.deque(maxlen=24)
        self.ticks_l1 = 0
        self.block = {"deadman": 0, "stale": 0, "front": 0, "hard": 0, "charge": 0}
        self.err_ticks = 0
        self.out = (0.0, 0.0)
        self.last_pick = None
        self.last_turn = False
        self.started = 0.0
        self.path_m = 0.0
        self._last_pose = None
        self.err = ""
        self._threads = []
        # 近距障碍记忆：防止「进盲区反而加速」
        self._near_seen = 0.0
        self._near_last = 9.9
        # 视觉否决（L2 看图下发，带 TTL）
        self.veto_until = 0.0
        self.veto_reason = ""
        self.vision = {}
        self.passages = []
        self.corridor = 9.9
        self.in_passage = False
        # ---- 真撞检测（2026-12-07）----
        # real_obs：撞过的世界系点（物理事实，与雷达虚拟障碍分开存）。
        # coll_event 是最近一次撞击的记录，供 stats/日志取证。
        self.real_obs = []
        self.coll_event = None
        self.coll_cool_until = 0.0
        # ---- 撞后/顶死恢复（2026-12-07，用户指令：撞了就退）----
        # recover：{"t0","until","reason"} 非空 = 正在后撤；
        # _stuck：{"t0","x","y","yaw"} 顶死观察窗的起点（命令在动、机身没挪）。
        self.recover = None
        self._stuck = None
        # recover_last：上一次后撤的结局留档（收撤后 recover 就清空了，
        # 真机上「它到底为什么停」必须事后还查得到）。
        # exit 取值：verified_front_clear / timeout / stalled
        self.recover_last = None
        # stall_hold_until：后撤实测「退不动」之后的前向禁行截止时刻。
        # 禁行期间只禁前进、允许转向（转开才有新方向），见 BACK_STALL_HOLD_S。
        self.stall_hold_until = 0.0

    def set_veto(self, ttl, reason, info=None):
        """L2 视觉说「前面过不去」时压住速度。TTL 到点自动失效，不会永久锁死。"""
        self.veto_until = time.time() + max(0.0, float(ttl))
        self.veto_reason = str(reason)[:120]
        if info:
            self.vision = dict(info)
            self.vision["t"] = time.time()
        return True

    def clear_veto(self):
        self.veto_until = 0.0
        self.veto_reason = ""
        return True

    # ---------------- 口子（视觉 + 雷达双确认）----------------
    @staticmethod
    def _win_hz(win):
        if len(win) < 3:
            return 0.0
        span = win[-1] - win[0]
        return round((len(win) - 1) / span, 1) if span > 0.05 else 0.0

    def geom(self):
        """机身几何：一律用厂家官方尺寸。

        在线帧差量测已停用 —— 实测证明它测不准（2026-12-07）：
        巡逻时量出 half_w=0.421 / nose=0.635 / corner=0.725，
        而官方站立尺寸 613×339mm 对应 half_w=0.1695 / nose=0.3065 /
        corner=0.350，**半宽差 2.5 倍**（狗不可能 0.84m 宽）。

        根因在方法本身：帧差法判「自身」靠的是「狗平移时距离不变」，
        可**侧面的墙在狗往前走时距离也几乎不变**（y=0.5m 的侧墙前进
        5cm，距离 0.500→0.5025），与狗自己的腿在数学上无法区分。
        于是 half_w 量出来的是「最近那面侧墙的距离」，不是机身。

        错误几何的下游代价（实测）：turn 闸 turn_lim=corner+0.10=0.825m，
        右侧明摆着空旷（L1 pick min=9.9）却转不过去，turn 拦了 3098 拍。

        官方数不是猜测 —— vbot.cn「基础参数」站立 613×339×569mm，
        出处/取回日期在 official_spec.py。nose 取最坏情况（假设雷达装在
        机身正中）：若雷达实际靠前，真实鼻距更小，这个值只会让狗更早停，
        不会让它撞。

        SelfModel 仍在跑并如实上报它的数（stats 里 learned/half_w/…），
        只是不再拿它当闸门判据。
        """
        return {"half_w": official_spec.HALF_W,
                "nose": official_spec.NOSE_WORST,
                "corner": official_spec.CORNER,
                "src": "official"}

    def set_passages(self, items, src="vision"):
        """视觉说「这儿有个口子能进」。只登记，不放宽任何闸门；
        能不能真进，由 L0 每拍用雷达做走廊校验说话。"""
        now = time.time()
        g = self.geom()
        if g is None:
            # 机身宽度还没量出来 → 无法判断钻不钻得过去，一律不登记。
            self.passages = []
            return 0
        need_w = 2.0 * (g["half_w"] + BODY_MARGIN)
        out = []
        for it in (items or [])[:6]:
            try:
                ang = float(it.get("ang"))
                w = float(it.get("width_m"))
            except Exception:
                continue
            if not it.get("height_ok", True):
                continue          # 桌子底下那种矮缝，钻不过去
            if w < need_w:
                continue          # 视觉自己说不够宽，直接丢
            out.append({"ang": ang, "width_m": w,
                        "kind": str(it.get("kind") or "")[:24],
                        "src": src, "t": now})
        self.passages = out
        return len(out)

    def _corridor_min(self, pts, heading):
        """把点旋到行进方向坐标系，只看「机身扫过的矩形走廊」里的点。

        这才是「能不能过去」的正确判据：
          * 椅腿在走廊两侧 0.3m 外 → 不挡路，可以钻过去
          * 椅腿在走廊正中 → 立刻停
        原来「正前方 0.4m 内有点就全停」把可通行的口子也一并否了。
        """
        g = self.geom()
        if g is None:
            return None           # 未知 ≠ 堵死。用 None 表示「这条判据不可用」，
                                  # 由调用方退回不依赖机身的 front/hard 闸。
                                  # 曾用 0.0 冒充堵死，把没标定完的狗永久锁在原地。
        c, s = math.cos(-heading), math.sin(-heading)
        half = g["half_w"] + BODY_MARGIN
        look = CORRIDOR_LOOK + g["nose"]
        best = 9.9
        for p in pts:
            if not isinstance(p, (list, tuple)) or len(p) < 2:
                continue
            x, y = float(p[0]), float(p[1])
            d = math.hypot(x, y)
            if not (SELF_HARD_R < d < 30.0):
                continue
            if self.sm.is_self(x, y):
                continue          # 在线学到的自身回波
            lon = x * c - y * s   # 沿行进方向
            lat = x * s + y * c   # 垂直行进方向
            if -0.05 < lon < look and abs(lat) < half:
                if lon < best:
                    best = lon
        return best

    # ---------------- 工具 ----------------
    def _lidar(self):
        with self.SH["lock"]:
            pts = list(self.SH.get("lidar") or [])
            lt = (self.SH.get("ts") or {}).get("lidar") or 0.0
        # 在线量帧间隔：冻结判据必须由实测帧率推出来，不能拍脑袋写 0.6s。
        # 实测雷达只有 3.2Hz，间隔 p90=0.597s、max=0.992s，
        # 25 秒里有 7 次间隔 >0.6s —— 写死 0.6s 会把正常抖动当成传感器死了。
        if lt and lt != self._last_lt:
            if self._last_lt:
                self._gaps.append(lt - self._last_lt)
            self._last_lt = lt
            self._last_new = time.time()
        return pts, lt

    def gap_p90(self):
        with self.lock:
            g = sorted(self._gaps)
        return g[int(len(g) * 0.9)] if len(g) >= 8 else 0.0

    def _pose(self):
        with self.SH["lock"]:
            return dict(self.SH.get("pose") or {})

    def _moving(self):
        with self.SH["lock"]:
            m = (self.SH.get("locomotion") or {}).get("motion") or ""
        return bool(m) and m not in ("IDLE", "UNKNOWN", "")

    def _pose_xy(self):
        p = self._pose()
        try:
            return (float(p.get("x") or 0.0), float(p.get("y") or 0.0))
        except Exception:
            return (0.0, 0.0)

    # ---------------- 真撞检测：IMU 冲击 + 命令运动 ----------------
    def _imu_now(self):
        """最新 IMU 概况（stats 用，不参与判定）。"""
        with self.SH["lock"]:
            imu = dict(self.SH.get("imu") or {})
        if not imu:
            return None
        return {"a": imu.get("a"), "age": round(time.time() - imu.get("t", 0), 2)}

    def _collision_tick(self, now, vx_cmd):
        """真撞 = 命令运动中 IMU 冲击超过步态包络（用户 2026-12-07 指令）。

        判据全部来自实测：静息 1.020g、步态瞬峰 1.469g，阈值 2.0g。
        虚拟雷达障碍（线/细杆）恰恰不产生冲击 —— 厂商栈看得见墙会拒走
        （实测 vx=0.20 命令顶着 0.48m 椅群一步不迈），看不见的线才会
        让狗真的绊上去：那正是本检测器要兜底的场景。撞上即停机 +
        在接触方位记一个世界系 REAL 标记（雷达没看见的障碍有了位置）。
        """
        if vx_cmd < COLL_ARM_VX or now < self.coll_cool_until:
            return False
        with self.SH["lock"]:
            hist = list(self.SH.get("imu_hist") or [])
            imu = dict(self.SH.get("imu") or {})
        if not hist:
            return False
        # 取命中时刻的加速度方向推接触方位；hist 里的峰值帧不一定
        # 是最后一帧，冲击方向用最近 0.35s 内的峰值样本（imu["a"]
        # 是最新帧，通常仍在冲击尾沿上，方向仍有效）。
        peak = None
        for t, a in hist[-60:]:
            if 0.0 <= now - t <= 0.35 and a > IMU_HIT_G:
                if peak is None or a > peak:
                    peak = a
        if peak is None:
            return False
        ax, ay = imu.get("ax", 0.0), imu.get("ay", 0.0)
        # 撞击瞬间：机身被障碍顶住 → 冲击沿接触法线反方向传入
        # → 接触方位 ≈ -(ax, ay)（机体系）。IMU 装反/坐标系差异由
        # REAL_MARK_D 的保守距离兜底（0.30m，接近 SELF_HARD_R）。
        bearing = math.atan2(-ay, -ax)
        pose = self._pose()
        yaw = float(pose.get("yaw") or 0.0)
        wb = yaw + bearing
        px, py = self._pose_xy()
        mark = {"x": round(px + REAL_MARK_D * math.cos(wb), 3),
                "y": round(py + REAL_MARK_D * math.sin(wb), 3),
                "a": round(peak, 2), "bearing": round(bearing, 2),
                "t": round(now, 2)}
        self.real_obs.append(mark)
        del self.real_obs[:-80]
        self.coll_event = mark
        self.coll_cool_until = now + COLL_COOLDOWN_S
        return True

    # ---------------- 撞后/顶死恢复：后撤（用户 2026-12-07 指令）----------------

    @staticmethod
    def _norm_deg(d):
        """角度差归一到 (-180,180]，防 yaw 环绕把小转角算成 360。"""
        while d > 180.0:
            d -= 360.0
        while d < -180.0:
            d += 360.0
        return d

    def _back_allowed(self, pts):
        """后向净空三态：True=可退 / False=退不得 / None=未知。

        判据只用两样有出处的东西，不拍脑袋：
          · SELF_R=0.52 —— 实测：900 点里 r<0.52 全是狗自己的头和腿；
          · STANDING_L=0.613 —— 厂家公布站立长度（official_spec）。
            雷达相对机身的偏移厂家没给，所以尾巴离雷达最坏可达整机身长。

        身后扇区（x<-0.25）里 r>SELF_R 的最近回波 rm：
          rm ≥ 0.613 → 尾巴最坏情况也碰不到它 → True（可见净空，全速退）
          0.52<rm<0.613 → 可能是尾巴自己也可能是墙 → None（未知，慢速退）
          一个都没有（全是自身回波，或背后 110° 盲区）→ None（未知）
        0.52~0.613 这一档**不能**判成「退不得」：实测那正是尾巴自己的位置，
        判死等于被自己的尾巴卡在原地（第一版就是这么写的，B7 抓出来的）。

        所以本方法永远不返回 False —— 「退不得」不是靠半径猜出来的，
        而是后撤过程里用雷达远场位移实测出来的（_recover_tick 的 stalled），
        或由 IMU 真撞检测在后退途中再撞一次兜住。
        """
        if not pts:
            return None
        rm = None
        for p in pts:
            if not isinstance(p, (list, tuple)) or len(p) < 2:
                continue
            x, y = float(p[0]), float(p[1])
            if x > -0.25:
                continue
            r = math.hypot(x, y)
            if r > BACK_REAR_SELF_R and (rm is None or r < rm):
                rm = r
        if rm is None:
            return None
        return True if rm >= BACK_REAR_CLEAR_R else None

    def _enter_recover(self, now, pts, reason, min_s=None):
        """撞后/顶死 → 进入后撤（先验后向净空）。已在撤就保持原窗口。

        min_s：本次后撤的最小时长。真撞传 BACK_HIT_MIN_S —— 撞上的东西
        雷达恰恰看不见，前向净空不能作为收撤依据；顶死传 BACK_MIN_S。
        """
        if self.recover:
            return
        back = self._back_allowed(pts)
        self.recover = {"t0": round(now, 2), "until": now + BACK_MAX_S,
                        "min_s": BACK_HIT_MIN_S if min_s is None else float(min_s),
                        "rear": "clear" if back else "unknown",
                        "reason": str(reason)[:80],
                        # 退不动的实测证据（由 _recover_tick 填）：
                        "probe": None, "shift": 0.0, "stalled": False}
        try:
            self.log("%s → 后撤脱困（≥%.1fs 最长 %.1fs，后向%s）" % (
                reason, self.recover["min_s"], BACK_MAX_S,
                "可见净空" if back else "未知→慢速+退不动检测兜底"))
        except Exception:
            pass

    def _recover_exit(self, rc, now, how):
        """后撤收场：清 recover、记账、把结局留进 recover_last。

        收撤之后 recover 就是 None 了，真机上「它到底为什么停」必须事后
        还查得到 —— 所以每次收场都留一份结局（含远场位移实测值）。
        """
        self.recover = None
        self.block["recover_done"] = self.block.get("recover_done", 0) + 1
        if how == "stalled":
            self.block["recover_stalled"] = \
                self.block.get("recover_stalled", 0) + 1
        self.recover_last = {
            "exit": how,
            "reason": rc.get("reason"),
            "rear": rc.get("rear"),
            "shift": rc.get("shift"),
            "pp": rc.get("pp"),
            "verified": bool(rc.get("verified")),
            "dur_s": round(now - rc["t0"], 2),
            "t": round(now, 2),
        }
        return True

    def _recover_tick(self, now, vel, pts):
        """后撤执行。退出条件只有一个：**已证实电机真的在出力后退**。

        三条出口：
          1. 退不动（IMU 峰峰值 < BACK_MOTOR_PP_MIN）→ 就地停机 + 前向禁行
             BACK_STALL_HOLD_S 秒（只允许转向），交上层重规划。
          2. 已证实退动 且 前向净空恢复 → 提前收撤，控制权交还。
          3. 撤满 BACK_MAX_S → 收撤。

        为什么必须先证实再谈「前向净空恢复」：撞上的东西雷达恰恰看不见，
        前向读数一路都是空旷的。若按净空收撤，退不动的狗会在「收撤→前进→
        再撞→再撤」里死循环（这正是 A5 与真机重复撞的根因）。

        判「电机动没动」用 IMU 峰峰值，不用雷达位移 —— 依据见常量区
        BACK_MOTOR_PP_MIN 的实测（静息 0.002~0.005 / 电机在蹬 0.149~0.591）。
        远场 ICP 位移照旧算出来写进 rc["shift"]，但只留档、不参与裁决。

        量不了就承认未知：IMU 样本不足 BACK_MOTOR_MIN_N 帧（IMU 断流）时
        **不**判退不动、**也不**提前收撤，撤满时长为止 —— 两个方向的误判
        都偏保守，且 IMU 真撞检测全程在岗兜底。
        """
        rc = self.recover
        if not rc:
            return False
        if now >= rc["until"]:
            self._recover_exit(rc, now, "timeout")
            return False
        elapsed = now - rc["t0"]
        # ---- 退不动的实测判据（IMU 当尺子：电机有没有在出力）----
        # 只看「余振期之后」的帧：撞上去的冲击会在 IMU 上留下一段余振，
        # 那不是电机出力（实测撞击峰值 2.19~3.51g，远高于步态 1.469g）。
        if elapsed >= BACK_MOTOR_SETTLE_S:
            with self.SH["lock"]:
                hist = list(self.SH.get("imu_hist") or [])
            vals = [float(a) for t, a in hist
                    if t >= rc["t0"] + BACK_MOTOR_SETTLE_S
                    and 0.0 <= now - t <= BACK_MOTOR_CHECK_S]
            if len(vals) >= BACK_MOTOR_MIN_N:
                pp = max(vals) - min(vals)
                rc["pp"] = round(pp, 4)
                rc["pp_n"] = len(vals)
                if pp < BACK_MOTOR_PP_MIN:
                    rc["stalled"] = True
                    self._recover_exit(rc, now, "stalled")
                    self.stall_hold_until = now + BACK_STALL_HOLD_S
                    try:
                        self.log("后撤退不动（IMU 峰峰值 %.4f < %.3f，%d 帧）→ "
                                 "就地停机，前向禁行 %.1fs（可转向）交重规划"
                                 % (pp, BACK_MOTOR_PP_MIN, len(vals),
                                    BACK_STALL_HOLD_S))
                    except Exception:
                        pass
                    vel.update(vx=0.0, vy=0.0, wz=0.0)
                    self.out = (0.0, 0.0)
                    return True   # 本拍已处置（停机），不把控制权还给外部指令
                rc["verified"] = True
        # ---- 远场位移只留档：量「退了多远」，不裁决「动没动」----
        if not rc.get("shift_done"):
            far = []
            for p in pts:
                if not isinstance(p, (list, tuple)) or len(p) < 2:
                    continue
                x, y = float(p[0]), float(p[1])
                if math.hypot(x, y) > BACK_FAR_R:
                    far.append((x, y))
            far = far[::max(1, len(far) // 60)]
            pr = rc.get("probe")
            if pr is None:
                if len(far) >= 6:
                    rc["probe"] = {"t": now, "far": far}
            elif now - pr["t"] >= BACK_STALL_CHECK_S:
                rc["shift_done"] = True
                if len(far) >= 6:
                    rc["shift"] = round(SelfModel._far_shift(pr["far"], far), 4)
        # ---- 只有证实退动了，才允许按前向净空提前收撤 ----
        if rc.get("verified") and elapsed >= rc.get("min_s", BACK_MIN_S):
            fm = None
            for p in pts:
                if not isinstance(p, (list, tuple)) or len(p) < 2:
                    continue
                x, y = float(p[0]), float(p[1])
                r = math.hypot(x, y)
                if r <= TOUCH_D or abs(math.atan2(y, x)) > 0.5236:
                    continue
                if fm is None or r < fm:
                    fm = r
            if fm is not None and fm >= BACK_FRONT_CLEAR:
                self._recover_exit(rc, now, "verified_front_clear")
                return False
        vx = BACK_VX if rc.get("rear") == "clear" else BACK_VX_SLOW
        vel.update(vx=vx, vy=0.0, wz=0.0)
        self.out = (vx, 0.0)
        self.block["recover_back"] = self.block.get("recover_back", 0) + 1
        return True

    def _stuck_probe(self, now):
        """顶死观察：上一拍命令在动、机身实际没挪也没转 → 后撤。

        覆盖用户看到的两类死循环：①顶着墙原地踏步（步态动、机身不动）；
        ②转到头转不动了还在原地扭。判据只看「命令 vs 实测位姿」，
        与障碍从哪来无关 —— 雷达看得见看不见都兜得住。
        """
        ovx, owz = self.out if self.out else (0.0, 0.0)
        if abs(ovx) < STUCK_CMD_VX and abs(owz) < STUCK_CMD_WZ:
            self._stuck = None
            return
        pose = self._pose()
        x, y = self._pose_xy()
        yaw = float(pose.get("yaw") or 0.0)
        if self._stuck is None:
            self._stuck = {"t0": now, "x": x, "y": y, "yaw": yaw}
            return
        st = self._stuck
        moved = math.hypot(x - st["x"], y - st["y"]) > STUCK_MOVE_M
        turned = abs(self._norm_deg(math.degrees(yaw - st["yaw"]))) > \
            STUCK_YAW_DEG
        if now - st["t0"] < STUCK_WINDOW_S:
            if moved or turned:
                # 窗口内实际动过 → 观察起点前移（正常行走不会误触）
                st.update({"t0": now, "x": x, "y": y, "yaw": yaw})
            return
        if not moved and not turned:
            self._stuck = None
            pts, _ = self._lidar()
            # 用户指令（2026-12-07）：「双目被挡」+「电机顶住」= 确认撞上了，
            # 就往后退。两条证据各自都不够（视觉会把线/反光当障碍；电机顶住
            # 可能是地面打滑），同时成立才是撞击的物理事实，写进 reason 留档。
            v = self.vision or {}
            blocked = (v.get("nearest_m") is not None and v.get("nearest_m") < 0.35)
            self._enter_recover(now, pts,
                                "确认撞击：双目被挡(%.2fm)+电机顶住" % v.get("nearest_m")
                                if blocked else "顶死：命令在动而机身未动",
                                min_s=BACK_MIN_S)
        else:
            self._stuck = {"t0": now, "x": x, "y": y, "yaw": yaw}

    def _charging(self):
        """充电判定必须以 charge_state / 电流方向为准，不能信 charging 布尔。

        实测：拔线后 bms 仍报 charging=true，但 charge_state=IDLE、
        current_ma=-2530（负=放电）。那个布尔是粘滞的，
        拿它当硬闸会让狗在拔线后被永久锁死 —— 这正是它一直不走的元凶之一。
        """
        with self.SH["lock"]:
            b = self.SH.get("bms") or {}
        cs = (b.get("charge_state") or "").upper()
        if cs:
            return cs == "CHARGING"
        cur = b.get("current_ma")
        if cur is not None:
            return float(cur) > 200.0     # 正=在充电
        return bool(b.get("charging"))

    @staticmethod
    def _sectors(pts):
        b = [{"n": 0, "min": 9.9} for _ in range(NSECT)]
        for p in pts:
            if not isinstance(p, (list, tuple)) or len(p) < 2:
                continue
            x, y = float(p[0]), float(p[1])
            d = math.hypot(x, y)
            if not (SELF_R < d < 30.0):
                continue
            a = math.atan2(y, x)
            i = int(((a + math.pi / NSECT) % (2 * math.pi)) / (2 * math.pi / NSECT)) % NSECT
            b[i]["n"] += 1
            if d < b[i]["min"]:
                b[i]["min"] = d
        out = []
        for i, v in enumerate(b):
            a = i * 2 * math.pi / NSECT
            if a > math.pi:
                a -= 2 * math.pi
            out.append({"i": i, "ang": a, "n": v["n"], "min": v["min"]})
        return out

    # ---------------- 覆盖栅格 ----------------
    def _cell(self, x, y):
        return (int(math.floor(x / GRID_RES)), int(math.floor(y / GRID_RES)))

    def _update_grid(self, pts, pose):
        """把这一帧雷达写进 map 系栅格：射线沿途 free，端点 occupied。
        位姿有漂移，所以这张图只用于「哪块没走过」的记账，绝不用于避障。"""
        px, py = pose.get("x"), pose.get("y")
        yaw = pose.get("yaw")
        if px is None or py is None or yaw is None:
            return
        c, s = math.cos(yaw), math.sin(yaw)
        self.visited.add(self._cell(px, py))
        with self.lock:
            for p in pts:
                if not isinstance(p, (list, tuple)) or len(p) < 2:
                    continue
                bx, by = float(p[0]), float(p[1])
                d = math.hypot(bx, by)
                if not (SELF_R < d < 8.0):
                    continue
                ux, uy = bx / d, by / d
                steps = max(1, int(d / GRID_RES))
                for k in range(steps):
                    t = (k + 0.5) * GRID_RES
                    wx = px + (ux * t) * c - (uy * t) * s
                    wy = py + (ux * t) * s + (uy * t) * c
                    self.grid.setdefault(self._cell(wx, wy), 1)
                wx = px + bx * c - by * s
                wy = py + bx * s + by * c
                self.grid[self._cell(wx, wy)] = 2

    def _unvisited_ahead(self, pose, ang, dist=1.5):
        """朝 (yaw+ang) 方向 dist 米处 3x3 格里有几个没走过 —— 越大越该去。"""
        px, py, yaw = pose.get("x"), pose.get("y"), pose.get("yaw")
        if px is None or py is None or yaw is None:
            return 0
        a = yaw + ang
        tx, ty = px + dist * math.cos(a), py + dist * math.sin(a)
        cx, cy = self._cell(tx, ty)
        n = 0
        with self.lock:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if (cx + dx, cy + dy) not in self.visited:
                        n += 1
        return n

    def frontiers(self, limit=8):
        """free 且至少一个邻居未知 = 前沿。返回 map 系坐标。"""
        with self.lock:
            free = [k for k, v in self.grid.items() if v == 1]
            out = []
            for (ix, iy) in free:
                if (ix, iy) in self.visited:
                    continue
                unk = 0
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    if (ix + dx, iy + dy) not in self.grid:
                        unk += 1
                if unk:
                    out.append(((ix + 0.5) * GRID_RES, (iy + 0.5) * GRID_RES, unk))
                    if len(out) >= limit * 6:
                        break
        out.sort(key=lambda t: -t[2])
        return out[:limit]

    # ---------------- L1 探索 5Hz ----------------
    def loop_l1(self):
        while True:
            time.sleep(0.20)
            if not self.auto or self.external:
                continue
            self.ticks_l1 += 1
            try:
                pts, lt = self._lidar()
                pose = self._pose()
                if not pts or time.time() - lt > STALE_S:
                    self.want = (0.0, 0.0)
                    continue
                # 与 L0 硬闸 3 同一条旁路（charge_override）。之前 L1 漏了这条：
                # 实测 patrol 时 charge_state=CHARGING，charge 计数 405 恰好等于
                # ticks_l1 405 —— L1 每拍都在充电闸 return，want 恒 (0,0)，
                # L0 再怎么放开转向也没方向可跟。
                if self._charging() and not self.charge_override:
                    self.want = (0.0, 0.0)
                    self.block["charge"] += 1
                    continue
                self._update_grid(pts, pose)
                # 路径长度（map 系，仅统计用）
                lp = self._last_pose
                if lp and pose.get("x") is not None:
                    self.path_m += math.hypot(pose["x"] - lp[0], pose["y"] - lp[1])
                if pose.get("x") is not None:
                    self._last_pose = (pose["x"], pose["y"])

                sec = self._sectors(pts)
                cand = [s for s in sec if abs(s["ang"]) <= 1.60 and s["min"] > SAFE_MIN]
                if not cand:
                    cand = [s for s in sec if abs(s["ang"]) <= 1.60]
                if not cand:
                    cand = sec
                # 用户策略：点少优先（点少=空旷=没扫过）；未走过格子数做加权
                for s in cand:
                    s["unvis"] = self._unvisited_ahead(pose, s["ang"])
                    s["score"] = s["n"] - 3.0 * s["unvis"]
                # GPT 给了目标：把朝向目标的扇区加分，但不越过安全净空
                # goal 是 (x, y) 二元组：必须先校验长度再下标，否则长度 1 的元组
                # 会被 `if self.goal` 放行（单元素元组是 truthy），在 goal[1] 上抛
                # IndexError 拖死整拍 L1。set_goal/start 也同样校验。
                if self.goal and len(self.goal) == 2 and pose.get("yaw") is not None:
                    ga = math.atan2(self.goal[1] - pose["y"], self.goal[0] - pose["x"]) - pose["yaw"]
                    ga = (ga + math.pi) % (2 * math.pi) - math.pi
                    for s in cand:
                        s["score"] -= 12.0 * max(0.0, 1.0 - abs(s["ang"] - ga) / 1.0)
                # 真撞过的方位绕行（撞点=雷达看不见的实体，撞了才有坐标）：
                # 标记 10 分钟内有效，按距离加权，罚分盖过其他项
                # （score 常规量级 |n| + |unvis*3| + |goal*12| ≤ 20）。
                if self.real_obs and pose.get("yaw") is not None:
                    t_now = time.time()
                    px, py, yaw = pose["x"], pose["y"], pose["yaw"]
                    for s in cand:
                        for m in self.real_obs:
                            if t_now - m["t"] > COLL_MARK_TTL:
                                continue
                            dx, dy = m["x"] - px, m["y"] - py
                            dm = math.hypot(dx, dy)
                            if dm > 2.5:
                                continue
                            ba = (math.atan2(dy, dx) - yaw
                                  + math.pi) % (2 * math.pi) - math.pi
                            if abs(ba - s["ang"]) < 0.35:
                                s["score"] -= 30.0 * (2.5 - dm) / 2.5
                                break
                cand.sort(key=lambda s: s["score"])
                # 视觉+雷达双确认的口子优先：点少不等于能过（椅腿缝就是点少但过不去），
                # 所以「能不能过」交给视觉判断语义 + 走廊校验尺寸，不靠点数。
                fresh = [q for q in self.passages if time.time() - q["t"] < PASS_TTL_S]
                if fresh:
                    bp = min(fresh, key=lambda q: abs(q["ang"]))
                    if abs(bp["ang"]) <= 1.60:
                        near = min(cand, key=lambda s: abs(s["ang"] - bp["ang"]))
                        best = dict(near)
                        best["ang"] = bp["ang"]
                        best["passage"] = bp["kind"] or "gap"
                        cand = [best] + [s for s in cand if s is not near]
                best = cand[0]
                # 防原地打转：上一拍刚转过，这拍只要大致朝空地就走
                go_straight = abs(best["ang"]) <= 0.30 or (self.last_turn and abs(best["ang"]) < 0.75)
                wz = 0.0 if go_straight else _clamp(0.9 * best["ang"], -MAX_WZ, MAX_WZ)
                self.last_turn = not go_straight
                front = sec[0]["min"]
                vx = CRUISE if front > SLOW_D else (CRUISE * 0.5 if front > 0.55 else 0.0)
                if best.get("passage"):
                    vx = max(vx, 0.14)   # 对准了口子就别被全向净空卡死，L0 走廊兜底
                self.want = (vx, wz)
                self.last_pick = {"i": best["i"], "ang": round(best["ang"], 3),
                                  "n": best["n"], "min": round(best["min"], 2),
                                  "unvis": best["unvis"]}
            except Exception as e:
                self.err = "L1 %s: %s" % (type(e).__name__, e)
                self.want = (0.0, 0.0)

    # ---------------- L0 反射 20Hz ----------------
    def loop_l0(self):
        while True:
            time.sleep(0.05)
            if self.vel_get() is None:
                continue
            self.ticks_l0 += 1      # 计环频率：被硬闸拦下也算跑了一拍
            self._t0win.append(time.time())
            try:
                self._tick_l0(time.time())
            except Exception as e:
                self.err = "L0 %s: %s" % (type(e).__name__, e)
                self.err_ticks += 1
                try:
                    self.vel_get().update(vx=0.0, vy=0.0, wz=0.0)
                except Exception:
                    pass

    def _tick_l0(self, now):
        """一拍反射。抽成独立方法是为了能被离线回放测试直接调用——
        闸门必须能在不动狗、不耗电的情况下被证明有效。"""
        if True:
                # 标定期间速度归标定环所有，L0 让位（否则会互相打架）
                if self.calib and self.calib.get("state") == "running":
                    return
                vel = self.vel_get()
                pts, lt = self._lidar()
                # 期望速度：自主模式用 L1；外部模式用「外部原始指令」。
                # 注意不读 self.out —— out 是 L0 叠加斥力之后的输出，
                # 拿输出回喂输入会让斥力逐拍复利（审计实测：下发
                # vx=0.22、wz=0，24 拍后 vx=0、wz=-0.6，原地转圈）。
                if self.auto and not self.external:
                    vx_w, wz_w = self.want
                else:
                    vx_w, wz_w = self.ext_cmd
                # --- 硬闸 1：失联（外部控速时才判；自主模式 L1 自己在喂）---
                dm = EXT_DEADMAN_S if self.external else DEADMAN_S
                if not self.auto and now - self.last_cmd > dm:
                    vel.update(vx=0.0, vy=0.0, wz=0.0)
                    self.out = (0.0, 0.0)
                    self.ext_cmd = (0.0, 0.0)
                    self.block["deadman"] += 1
                    return
                # --- 硬闸 2：雷达过期 ---
                if now - lt > STALE_S or not pts:
                    vel.update(vx=0.0, vy=0.0, wz=0.0)
                    self.out = (0.0, 0.0)
                    self.block["stale"] += 1
                    return
                # --- 硬闸 3：充电 ---
                # override_charge：用户显式旁路（2026-12-06，BMS 在
                # CHARGING/IDLE 间抖动、净电流 ±1~2A 翻转，把速度闸得
                # 一顿一顿）。旁路时不算 block，stats 里如实报。
                if self._charging() and not self.charge_override:
                    vel.update(vx=0.0, vy=0.0, wz=0.0)
                    self.out = (0.0, 0.0)
                    self.block["charge"] += 1
                    return
                # --- 硬闸 3.5：真撞检测（raw 模式也生效）---
                # 用户指令（2026-12-07）：以扭矩/冲击为「真撞」的物理证据。
                # raw 直通关掉的是虚拟雷达闸（front/panic/turn），不是这一道：
                # 真撞了必须停 —— 这正是 raw 模式下唯一还在岗的物理防线。
                if self._collision_tick(now, abs(vx_w)):
                    vel.update(vx=0.0, vy=0.0, wz=0.0)
                    self.out = (0.0, 0.0)
                    self.block["real_collision"] = \
                        self.block.get("real_collision", 0) + 1
                    try:
                        self.log("真撞 a=%.2fg 方位%.0f° → 停机+标记(%.2f,%.2f)"
                                 % (self.coll_event["a"],
                                    math.degrees(self.coll_event["bearing"]),
                                    self.coll_event["x"], self.coll_event["y"]))
                    except Exception:
                        pass
                    # 停只是第一步 —— 顶着障碍继续原地扭是死循环（用户指令
                    # 2026-12-07：撞了就该往后退，已经转不动了只能退）。
                    self._enter_recover(now, pts, "真撞 a=%.2fg" %
                                        self.coll_event["a"])
                    return
                # --- 硬闸 3.6：后撤脱困（撞后/顶死）---
                # 在 raw 直通之前：后撤是物理安全动作，不受 raw 影响。
                # 撤到「时间到」或「证实退动+前向净空恢复」即止，控制权交还上层。
                if self.recover and self._recover_tick(now, vel, pts):
                    return
                # --- 顶死探测：命令在动、机身没挪也没转 → 触发后撤 ---
                # 覆盖用户看到的两类死循环（顶着墙原地踏步 / 转到头转不动
                # 还在扭）。放在这里是为了 raw 模式下同样生效。
                self._stuck_probe(now)
                # --- 硬闸 3.7：后撤实测「退不动」后的前向禁行 ---
                # 退不动 = 身后被顶住，此时再往前拱只会重撞同一个位置
                # （用户 m07603 的原话：已经转不动了，只能往后退）。禁行期间
                # 只禁**前进**、保留转向：原地转开才有新方向；若连转向一起禁
                # 就退化成「卡死等救援」，与脱困目标相反。
                # 放在 raw 直通之前 —— raw 关掉的是虚拟雷达闸，不是这一道。
                if now < self.stall_hold_until:
                    if vx_w > 0.0:
                        vx_w = 0.0
                    self.block["stall_hold"] = self.block.get("stall_hold", 0) + 1
                # --- raw 直通：外部指令零门控下发 ---
                # 用户指令（2026-12-06）：位置完全够、把安全防御绕过/关掉。
                # L0 的 front/panic 闸被步态自腿回波误触（panic 204 次把
                # wz 也清零）；自体掩码 L0 里没有。控制脚本侧有完整的
                # 槽宽+前停+无进展判据（带步态遮蔽），安全责任移交脚本。
                # 失联闸+雷达过期闸保留（脚本崩了/瞎了都得停）。
                if self.external and self.raw_mode:
                    vel.update(vx=vx_w, vy=0.0, wz=wz_w)
                    self.out = (vx_w, wz_w)
                    return
                # --- 喂在线自身模型：狗平移时世界点会挪、自身点不动 ---
                self.sm.feed(pts, self._pose_xy(), self._moving())
                g = self.geom()      # 实测优先；没量出来 → 官方回退
                # 硬闸 0（unlearned 锁死）已由官方回退解除：厂家公布的
                # 整机尺寸是可查的权威事实（vbot.cn，见 official_spec.py），
                # 不是拍脑袋的数。实测量出来后仍以实测为准。
                # 走廊/口子判据用 half_w+余量（策略选择）；
                # panic 判据用物理半宽 —— 前进是纯平移（vy 恒 0），
                # 只有 |y| < 物理半宽的点才真落在前进足迹里；旋转扫掠
                # 由 turn 闸单独守（corner 半径）。
                half_w = g["half_w"] + BODY_MARGIN      # 走廊用
                half_w_phys = g["half_w"]               # panic 用
                # --- 近场斥力（打分用 SELF_R）+ 安全闸（用在线自身掩码）---
                rx = ry = 0.0
                near_n = 0
                md = []          # 运动方向 ±45°
                fd = []          # 正前方 ±22.5°
                sd = []          # 旋转方向的侧向 ±60°
                panic = 9.9
                for p in pts:
                    if not isinstance(p, (list, tuple)) or len(p) < 2:
                        continue
                    x, y = float(p[0]), float(p[1])
                    d = math.hypot(x, y)
                    if not (0.0 < d < 30.0):
                        continue
                    ux, uy = x / d, y / d
                    # 斥力：只用远场干净点，避免自身回波把狗推歪
                    if SELF_R < d < NEAR_R:
                        w = (NEAR_R - d) / NEAR_R
                        rx -= w * ux
                        ry -= w * uy
                        near_n += 1
                    # 安全：自身回波由在线模型认定，不用任何硬编码角带。
                    if self.sm.is_self(x, y):
                        continue
                    if d < SELF_HARD_R:
                        continue
                    if d < PANIC_D:
                        # 「极近」按前进足迹判：vy 恒 0（纯平移），只有
                        # |y| < 物理半宽 的点才真会被前进扫到。
                        # 不加 BODY_MARGIN —— 余量是口子/走廊的策略选择；
                        # 拿它当撞判据，未学出掩码时狗自己的腿
                        # （实测 0.23~0.35m）会被判成撞 → 狗被自己锁死。
                        # 旋转扫掠由下方 turn 闸单独守（corner 半径）。
                        if abs(y) < half_w_phys and x > -0.05:
                            panic = min(panic, d)
                    if vx_w > 0.01 and ux > 0.7071:
                        md.append(d)
                    if ux > 0.9239:
                        fd.append(d)
                    if abs(uy) > 0.5:
                        sd.append((1 if uy > 0 else -1, d))
                md.sort()
                fd.sort()
                # 安全闸一律用最小值，不用 nth —— nth 只服务于 L1 打分
                motion_min = md[0] if md else 9.9
                front = fd[0] if fd else 9.9
                self.front_raw = front
                self._front_nth = fd[min(FRONT_NTH - 1, len(fd) - 1)] if fd else 9.9
                self.front_n = len(fd)

                # --- 盲区记忆：近距障碍突然消失，不许因此加速 ---
                if front < FRONT_STOP_D or motion_min < HARD_D:
                    self._near_seen = now
                    self._near_last = min(front, motion_min)
                blind_hold = (now - self._near_seen) < BLIND_HOLD_S and front > 3.0

                # --- 斥力：必须按点数归一化，否则点数就是速度 ---
                # 实测（2026-12-07 10:18）：rx/ry 是对 0.52~1.2m 内**每个点**累加
                # 的（60 点墙 → rx≈-10），乘 K_REP_X=0.10 之后把 vx_o 直接压到 0，
                # 而且不计入任何闸门计数 —— 表现为「block 全 0 却 out=[0,0]」。
                # 归一化后 rx/ry 只表示「近场障碍的合成方向」，与点数无关。
                if near_n:
                    rx /= near_n
                    ry /= near_n
                vx_o = _clamp(vx_w + K_REP_X * rx, 0.0, MAX_VX)
                # --- 按剩余净空限速（刹车律）---
                # 判据：雷达一帧间隔 + 两级流水之内狗走过的距离，必须不超过
                # 「前向净空 - 机身前缘」。否则这一帧看到 0.5m 空地，下一帧
                # 到来之前狗已经撞上去了 —— 实测 2026-12-07 10:15 连撞 4 次。
                #
                # 只用正前 ±22.5° 锥（front）：机身 613×339mm，锥外的点要落进
                # 前进足迹必须 d*sinθ < 0.1695 → 45° 时 d < 0.24，已经在 TOUCH_D
                # 以内，本来就该停，不参与刹车计算。
                gp = self.gap_p90()
                gap = gp if gp >= 0.10 else LIDAR_GAP_FLOOR
                brake_v = max(0.0, front - TOUCH_D) / (gap + REACT_PIPE_S)
                if vx_o > brake_v:
                    vx_o = brake_v
                    self.block["brake"] = self.block.get("brake", 0) + 1
                wz_o = wz_w
                if near_n:
                    # 转向斥力只用**横向分量 ry**（已按点数归一化）。
                    #
                    # 实测（2026-12-07 10:18）：原实现用 ra=atan2(ry,rx) 当转向量。
                    # 正前方对称障碍时 ry≈0、rx<0 → atan2 给 ±π，符号由浮点噪声
                    # 决定 → 狗对着正前方的墙左右随机摆。这正是用户 m08818 说的
                    # 「为什么又是左右摆动」的根因。
                    #
                    # 横向分量本身才是「该往哪边躲」：ry<0 表示左侧有东西推狗
                    # 往右 → wz 减小（wz>0 为左转）。ry≈0 就是没有偏向，不转。
                    wz_o = _clamp(wz_w + K_REP_W * ry, -MAX_WZ, MAX_WZ)
                # --- 硬闸 4/5/8：先问「机身走廊里有没有东西」---
                # 视觉说这儿有口子、且我们已经对准它 → 用走廊判据钻过去；
                # 否则用保守的全向净空判据。走廊判据每拍都跑，不是放宽安全，
                # 是把「前方有点就停」换成「我身体会扫到的地方有点才停」。
                corr = self._corridor_min(pts, 0.0)
                self.corridor = 9.9 if corr is None else corr
                fresh = [q for q in self.passages if now - q["t"] < PASS_TTL_S]
                aligned = [q for q in fresh if abs(q["ang"]) <= 0.35]
                self.in_passage = bool(aligned) and corr is not None
                if self.in_passage:
                    # 钻口子：只在走廊被占时停，限速更慢。
                    # 门槛 = 机身前缘 + 触碰余量（0.3065+0.04），不是 nose+0.12：
                    # 后者 0.43m 把「还没碰到」当成「被占」，窄缝永远钻不过去。
                    if corr < (g["nose"] if g else 9.9) + TOUCH_MARGIN:
                        vx_o = 0.0
                        self.block["pass_stop"] = self.block.get("pass_stop", 0) + 1
                    else:
                        vx_o = min(vx_o, 0.12 if corr < 0.60 else 0.16)
                else:
                    if front < FRONT_STOP_D:
                        vx_o = 0.0
                        self.block["front"] += 1
                    if motion_min < HARD_D:
                        vx_o = 0.0
                        self.block["hard"] += 1
                    if panic < PANIC_D:
                        vx_o = 0.0   # 只拦前进；转向由 turn 闸单独守
                        self.block["panic"] = self.block.get("panic", 0) + 1
                # --- 硬闸 6：盲区保持 ---
                if blind_hold:
                    vx_o = 0.0
                    self.block["blind"] = self.block.get("blind", 0) + 1
                # --- 硬闸 7：原地旋转也要看侧向（原来纯转身完全无保护）---
                if abs(wz_o) > 0.05 and vx_o < 0.05:
                    sgn = 1 if wz_o > 0 else -1
                    # 旋转扫掠半径 = 机身角半径（官方 613×339mm → corner 0.350）。
                    #
                    # 不加 BODY_MARGIN，也不看 sm.ready —— 实测教训（2026-12-07）：
                    # ① 原先 sm.ready 为真时走 turn_lim=corner+0.10 那条分支，
                    #    而 corner 用的是被证伪的在线量测（0.725），加余量后
                    #    0.825m，右侧明摆着空旷（L1 pick min=9.9）却转不动，
                    #    turn 拦了 3098 拍。
                    # ② 换成官方 corner=0.350 后余量仍不能要：turn_lim=0.450
                    #    恰好压在狗自己的腿回波上（实测两组对角腿
                    #    d=0.437~0.449，方位 +40°/-146°，相差 186°），
                    #    转向被自己的腿每拍拦死。
                    # 物理上旋转只扫到 corner 半径，圈外的点转不到，
                    # 圈内的点由 is_self 掩码过滤后才是真障碍。
                    corner_r = g["corner"]
                    turn_lim = corner_r
                    cand = [d for s, d in sd if s == sgn]
                    smin = min(cand or [9.9])
                    if smin < turn_lim:
                        wz_o = 0.0
                        self.block["turn"] = self.block.get("turn", 0) + 1
                # --- 硬闸 8：极近单点（钻口子时已由走廊判据接管）---
                # 只拦**前进**，转向放行 —— 判据与执行必须一致：
                # 上面 panic 判据的注释写着「前进是纯平移（vy 恒 0），旋转扫掠
                # 由 turn 闸单独守（corner 半径）」，若这里连 wz 一起清零，
                # 就是自己写下的约定自己违反。
                #
                # 实测教训（2026-12-07）：未学出自身掩码时狗自己的前腿/胸口
                # 回波（panic 触发点 d=0.238 x=+0.200 y=+0.129、front_min=0.260）
                # 每拍都判 panic。原先 wz 也清零 → L1 要转向、panic 每拍清零
                # → 狗一步不动 → 自身掩码永远学不出来 → panic 永远触发。
                # 死锁：panic 660 拍、位移 0.01m、L1 始终选 ang=1.571 要转。
                # 转向有 turn 闸（corner 半径 + 侧向 sd 带）单独守，原地转
                # 不会撞上「前进足迹内的点」，放行转向不降低安全性。
                if panic < PANIC_D and not aligned:
                    vx_o = 0.0
                    self.block["panic"] = self.block.get("panic", 0) + 1
                # --- 硬闸 9：视觉否决（雷达看不见的玻璃/细杆/悬垂物）---
                # 用户指令（2026-12-07）：双目说被挡**不是**停机理由 —— 视觉只是
                # 「可能是障碍」的线索。只有「双目被挡」+「电机顶住」同时成立
                # 才是确认撞击，那种情况由 _stuck_probe 转入后撤（见其 reason）。
                # 这里只记账，不清速度：实测 veto 每 6s 否决一次（nearest_m<0.35），
                # 加上原先清零 vx，狗在椅子堆里一步都迈不出去。
                if now < self.veto_until:
                    self.block["veto"] = self.block.get("veto", 0) + 1
                # --- 硬闸 3.7 续：禁行期内连斥力也不许把狗往前拱 ---
                # vx_w 已在闸 3.7 里归零，但后方斥力（rx>0）会把 vx_o 抬起来，
                # 禁行就漏了。这里在最终出口再守一次，wz 原样保留。
                if now < self.stall_hold_until:
                    vx_o = 0.0
                vel.update(vx=round(vx_o, 3), vy=0.0, wz=round(wz_o, 3))
                self.out = (vx_o, wz_o)

    # ---------------- 控制面 ----------------
    def ensure_threads(self):
        if not self._threads:
            for fn, nm in ((self.loop_l1, "auto_l1"), (self.loop_l0, "auto_l0")):
                t = threading.Thread(target=fn, name=nm, daemon=True)
                t.start()
                self._threads.append(t)
        if not self.started:
            self.started = time.time()

    def start(self, goal=None, src=""):
        self.auto = True
        self.external = False
        self.started = time.time()
        self.path_m = 0.0
        self._last_pose = None
        if goal and len(goal) == 2:      # 长度守卫：短元组会被下标抛 IndexError
            self.goal = (float(goal[0]), float(goal[1]))
            self.goal_src = src
        self.ensure_threads()
        return True

    def stop(self):
        self.auto = False
        self.want = (0.0, 0.0)
        vel = self.vel_get()
        if vel is not None:
            try:
                vel.update(vx=0.0, vy=0.0, wz=0.0)
            except Exception:
                pass
        return True

    def set_goal(self, x, y, src="gpt"):
        self.goal = (float(x), float(y))     # 恒为长度 2 的二元组
        self.goal_src = src
        return True

    def clear_goal(self):
        self.goal = None
        self.goal_src = ""

    # ---------------- 机身标定：用极小平移量出自身回波与轮廓 ----------------
    CAL_SPEED = 0.05       # 标定爬行速度 m/s（策略）
    CAL_DIST = 0.10        # 最多爬这么远 m（策略：10cm 足够分离自身/世界）
    CAL_TIMEOUT = 20.0     # 秒（策略）
    CAL_STALE_S = 2.5      # 标定阶段允许的帧龄；爬行 5cm/s，2.5s≈12cm，由 TTC 兜底
    CAL_TTC_MIN = 1.5      # 秒：任何点的「距离/接近率」低于此值立刻停。
                           # 这是反应预算，不是机身尺寸猜测 —— 不需要知道机身多大。

    def calibrate(self):
        """量机身，不猜机身。狗爬 <=10cm，帧差分离自身回波，从自身点量轮廓。
        中止判据用 TTC（距离/接近率），与机身尺寸无关，所以没量出来时也安全。"""
        if self.calib and self.calib.get("state") == "running":
            return {"ok": False, "why": "already running"}
        self.calib = {"state": "running", "dist": 0.0, "ticks": 0,
                      "abort": None, "t0": time.time()}
        threading.Thread(target=self._cal_run, name="calib", daemon=True).start()
        return {"ok": True, "state": "running"}

    def _cal_run(self):
        c = self.calib
        vel = self.vel_get()
        p0 = self._pose_xy()
        hist = []          # (时刻, 第3小距离) 用于稳健的接近率估计
        last_lt, frozen = None, 0
        last_moves = 0
        try:
            while True:
                now = time.time()
                # 行程/时长上限自适应：SelfModel 一次「有效比对」要求位移
                # ≥ move_min（静止噪声底的 2×p90），NEED 次比对需要的总行程
                # 远超固定 CAL_DIST=0.10 —— 离线实测 move_min=0.0979 时
                # 0.10m 只够 1 次比对，标定永远学不完（审计）。
                # 上限封 0.50m：前向净空闸 FRONT_STOP_D=0.75m，留 0.25m
                # 余量给地板判据兜底 —— 这是策略选择，写在明面上。
                cal_dist = min(0.50, max(self.CAL_DIST,
                                         (SelfModel.NEED + 1) * self.sm.move_min))
                # 时长同步放宽：基线期（BASE_N 帧 @3.2Hz ≈ 6.3s）+
                # 爬行（cal_dist/CAL_SPEED）×2 冗余（雷达掉帧、WiFi 抖动）
                cal_tout = max(self.CAL_TIMEOUT,
                               25.0 + cal_dist / self.CAL_SPEED * 2.0)
                c["cal_dist"] = round(cal_dist, 3)
                if now - c["t0"] > cal_tout:
                    c["abort"] = "timeout"
                    break
                if self._charging():
                    c["abort"] = "charging"
                    break
                pts, lt = self._lidar()
                # 标定阶段对「帧龄」宽容、对「帧不动」零容忍。
                # 实测采集端会积压：lidar_age 4.32→2.68→1.91→1.61→1.52→1.21 单调下降，
                # 说明时间戳在推进、只是在回放旧帧。用 STALE_S=1.0 一刀切会在 5 秒内
                # 掐死唯一能解开死锁的标定。爬行只有 5cm/s，2.5s 帧龄 ≈ 12cm 误差，
                # 而标定本来就要靠 TTC 兜底，风险可控。
                # 真正致命的是时间戳冻住（传感器死了）—— 那必须立刻中止。
                if not pts:
                    c["abort"] = "lidar_empty"
                    break
                if lt == last_lt:
                    # 冻结上限由实测帧间隔推出来：2.5×p90，至少 1.2s。
                    # 实测 3.2Hz、p90=0.597s、max=0.992s，写死 0.6s 会误杀。
                    lim = max(1.2, 2.5 * self.gap_p90())
                    if now - self._last_new > lim:
                        c["abort"] = "lidar_frozen %.2fs>%.2fs" % (
                            now - self._last_new, lim)
                        break
                else:
                    last_lt = lt
                if now - lt > self.CAL_STALE_S:
                    c["abort"] = "lidar_stale age=%.2f" % (now - lt)
                    break
                pose = self._pose_xy()
                self.sm.feed(pts, pose, self._moving())
                c["ticks"] += 1
                c["dist"] = round(math.hypot(pose[0] - p0[0], pose[1] - p0[1]), 4)
                # 标定防撞：用「站立时实测的安全地板」，不用 TTC。
                # TTC 拿全局第3小距离算接近率 —— 那个点是狗自己的腿，
                # 腿一摆就算出 0.163m/s 的假接近率，1.07s 判撞，标定自杀。
                # 站立时狗没撞到任何东西，说明此刻所有回波都是安全的；
                # 地板 = 站立最近距离 − 2×实测摆动幅度，全部来自测量。
                ds = sorted(math.hypot(float(p[0]), float(p[1]))
                            for p in pts
                            if isinstance(p, (list, tuple)) and len(p) >= 2)
                dmin = ds[0] if ds else 9.9
                floor = self.sm.safe_floor
                if floor is not None and dmin < floor:
                    c["abort"] = "floor d=%.3f < %.3f" % (dmin, floor)
                    break
                c["near"] = round(dmin, 3)
                c["floor"] = round(floor, 3) if floor is not None else None
                if self.sm.ready:
                    c["abort"] = None
                    break
                # 行程上限用雷达自证的累计位移，不用 SLAM 位姿
                # （位姿不跟走：实测爬了 6cm 它只报 0.7cm，用它永远到不了上限）。
                # 只在「确实认定了一次移动」时累加 —— last_shift 每帧都对着同一个
                # 参考帧重算，逐帧相加会把静止残差也累进去，6 帧就假报走了 10cm。
                if self.sm.moves > last_moves:
                    c["radar_dist"] = round(c.get("radar_dist", 0.0)
                                            + self.sm.last_shift, 4)
                    last_moves = self.sm.moves
                if c.get("radar_dist", 0.0) >= cal_dist:
                    c["abort"] = "dist_limit"
                    break
                if self.sm.base_ready:
                    # 每拍重新取发布器：开局取一次的话，节点刚重启 VEL=None
                    # 就会全程拿着 None，速度算了但一个字节都没发出去。
                    vel = self.vel_get()
                    if vel:
                        # 先站着把静止噪声底量完，再爬。否则尺子没标定就开学，
                        # 会把真实障碍当自身回波（曾量出狗宽 1.09m）。
                        vel.update(vx=self.CAL_SPEED, vy=0.0, wz=0.0)
                        c["vel"] = vel.info()
                time.sleep(0.05)
        except Exception as e:
            c["abort"] = "%s: %s" % (type(e).__name__, e)
        finally:
            try:
                if vel:
                    vel.halt()
            except Exception:
                pass
            c["state"] = "done"
            c["geom"] = self.sm.stats()
            c["learned"] = self.sm.ready
            self.log("calib done learned=%s %s" % (self.sm.ready, c.get("abort")))

    def reset_map(self):
        with self.lock:
            self.grid.clear()
            self.visited.clear()
        self.path_m = 0.0
        self._last_pose = None

    def stats(self):
        with self.lock:
            free = sum(1 for v in self.grid.values() if v == 1)
            occ = sum(1 for v in self.grid.values() if v == 2)
            vis_free = sum(1 for k in self.visited if self.grid.get(k) == 1)
        pct = round(100.0 * vis_free / free, 1) if free else 0.0
        return {
            "auto": self.auto, "external": self.external,
            "want": [round(v, 3) for v in self.want],
            "ext_cmd": [round(v, 3) for v in self.ext_cmd],
            "out": [round(v, 3) for v in self.out],
            "ticks_l0": self.ticks_l0, "ticks_l1": self.ticks_l1,
            "hz_l0": self._win_hz(self._t0win),
            "hz_l1": self._win_hz(self._t1win),
            "block": dict(self.block), "pick": self.last_pick,
            "goal": list(self.goal) if self.goal else None, "goal_src": self.goal_src,
            "cells_free": free, "cells_occ": occ, "cells_visited": len(self.visited),
            "explored_pct": pct, "path_m": round(self.path_m, 2),
            "frontiers": [[round(a, 2), round(b, 2), c] for a, b, c in self.frontiers(6)],
            "err": self.err,
            "front": round(getattr(self, "front_raw", 9.9), 3),
            "err_ticks": self.err_ticks,
            "front_nth": round(getattr(self, "_front_nth", 9.9), 3),
            "front_n": getattr(self, "front_n", 0),
            "charging": self._charging(),
            "charge_override": self.charge_override,
            "raw_mode": self.raw_mode,
            # 真撞检测：计数 + 最近撞击 + 撞过的世界系点（age 秒）
            "real_collisions": self.block.get("real_collision", 0),
            "coll_event": self.coll_event,
            "real_obs": [dict(m, age=round(time.time() - m["t"], 1))
                         for m in self.real_obs[-8:]
                         if time.time() - m["t"] < COLL_MARK_TTL],
            "imu_now": self._imu_now(),
            # 撞后/顶死恢复：正在后撤时给出原因与剩余时间，便于上层判读
            "recover": (dict(self.recover,
                             left_s=round(max(0.0, self.recover["until"] - time.time()), 2))
                        if self.recover else None),
            "recover_count": self.block.get("recover_back", 0),
            "recover_done": self.block.get("recover_done", 0),
            "recover_stalled": self.block.get("recover_stalled", 0),
            # 上一次后撤的结局（recover 清空后仍可查）：exit/远场位移实测/时长
            "recover_last": self.recover_last,
            # 退不动后的前向禁行剩余秒数（0 = 不在禁行）；只禁前进、允许转向
            "stall_hold_left": round(max(0.0, self.stall_hold_until - time.time()), 2),
            "corridor": round(self.corridor, 3),
            "in_passage": self.in_passage,
            "passages": [{"ang": round(q["ang"], 3), "width_m": q["width_m"],
                          "kind": q["kind"], "age": round(time.time() - q["t"], 1)}
                         for q in self.passages],
            "veto_left": round(max(0.0, self.veto_until - time.time()), 2),
            "veto_reason": self.veto_reason,
            "vision": self.vision,
            "limits": {"deadman_s": DEADMAN_S, "ext_deadman_s": EXT_DEADMAN_S,
                       "stale_s": STALE_S,
                       "hard_d": HARD_D, "near_r": NEAR_R, "self_r": SELF_R,
                       "self_hard_r": SELF_HARD_R, "front_stop_d": FRONT_STOP_D,
                       "panic_d": PANIC_D,
                       "body_margin": BODY_MARGIN,
                       "max_vx": MAX_VX, "max_wz": MAX_WZ},
            # 机身几何：self 模型原始状态（learned=false 时三个值是 null）
            # + 当前生效值 effective（实测 or 官方回退，带 src 供上游核对）
            "geom": dict(self.sm.stats(), effective=self.geom()),
            "calib": self.calib,
        }