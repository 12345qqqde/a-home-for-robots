#!/usr/bin/env python3
"""小屏自检: 依次刷 红/绿/蓝/白/黑, 看屏幕到底通不通.
用法 (在 X5 上, 先停掉表情服务):  python3 screen_test.py
"""
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import numpy as np

print('spidev 设备:', flush=True)
import glob
for p in glob.glob('/dev/spidev*'):
    print('  ', p, flush=True)

from roboeyes_x5 import ILI9341, W, H

print('屏幕 %dx%d, DC/RST 见 roboeyes_x5.py' % (W, H), flush=True)
lcd = ILI9341()
print('初始化完成', flush=True)

for name, rgb in (('红', (255, 0, 0)), ('绿', (0, 255, 0)), ('蓝', (0, 0, 255)),
                  ('白', (255, 255, 255)), ('黑', (0, 0, 0)), ('橙', (247, 90, 0))):
    img = np.zeros((H, W, 3), np.uint8)
    img[:, :] = rgb
    t = time.time()
    lcd.blit(img)
    print('%s 已刷 (%.0f ms)' % (name, (time.time() - t) * 1000), flush=True)
    time.sleep(1.5)
print('自检结束', flush=True)
