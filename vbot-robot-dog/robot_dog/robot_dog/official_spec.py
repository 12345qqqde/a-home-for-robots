"""厂家公布的整机尺寸 —— 不是猜的，是官方规格书上的数。

来源：维他动力官网产品页 https://www.vbot.cn/Detail 「基础参数」栏
      机型自证：/proc/device-tree/model = "VitaDynamics vita01 c_mbbm1.0"
核对：https://www.roboatlas.ai/zh-CN/products/datou-bobo（转载同一组数）
取回时间：2026-12-06

为什么用官方数而不是自己量：
  机身宽度是厂家设计值，公布在规格书上，属于「可查的权威事实」，
  和「我拍脑袋填 0.34」是两回事。前者有据可查、可复核、可追责；
  后者是硬编码。规矩禁的是后者。

仍然要在线量的：雷达原点在机身里的位置（厂家没公布安装偏移），
  以及自身回波的实际分布。官方尺寸给包络，实测给偏移，两者互校。
"""

import math

SOURCE_URL = "https://www.vbot.cn/Detail"
SOURCE_SECTION = "基础参数"
RETRIEVED = "2026-12-06"
MODEL = "VitaDynamics vita01 (Vbot 超能机器狗 / 大头 BoBo)"

# 单位：米。原文毫米，除以 1000。
STANDING_L = 0.613      # 站立 长613毫米
STANDING_W = 0.339      # 站立 宽339毫米
STANDING_H = 0.569      # 站立 高569毫米
LYING_L, LYING_W, LYING_H = 0.676, 0.350, 0.343      # 趴下 676×350×343
MINFOOT_L, MINFOOT_W, MINFOOT_H = 0.524, 0.339, 0.343  # 最小占地 524×339×343

MASS_KG = 16.0
SPEED_MS = 4.0 * 1000 / 3600     # 官网「运动速度 4公里每小时」≈1.111 m/s

# 横向半宽：宽度的一半，这是「能不能挤过去」的直接判据
HALF_W = STANDING_W / 2.0        # 0.1695 m

# 雷达→鼻端偏移：厂家未公布安装位置。
# 取最坏情况 = 机身长度的一半（假设雷达装在机身正中）。
# 若雷达实际靠前，真实偏移更小，这个值只会让我们更早停，不会撞。
# 在线量出真实偏移后以实测为准。
NOSE_WORST = STANDING_L / 2.0    # 0.3065 m

# 原地旋转扫掠半径（雷达在机身中心假设下）：站立包络对角线的一半。
# 旋转时狗扫过的最大半径就是它自己的对角线 —— 转弯闸用这个。
CORNER = math.hypot(STANDING_L / 2.0, STANDING_W / 2.0)    # ≈ 0.350 m


def as_dict():
    return {
        "src": "official", "url": SOURCE_URL, "retrieved": RETRIEVED,
        "model": MODEL,
        "standing_lwh": [STANDING_L, STANDING_W, STANDING_H],
        "half_w": HALF_W, "nose_worst": NOSE_WORST, "corner": round(CORNER, 4),
        "speed_ms": round(SPEED_MS, 3),
    }
