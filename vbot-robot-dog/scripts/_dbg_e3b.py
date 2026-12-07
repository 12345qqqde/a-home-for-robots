# -*- coding: utf-8 -*-
"""临时调试：E3b 为什么 recover_last 是 None。"""
import sys, os, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "robot_dog", "robot_dog"))
import autonomy_core as AC

src = open(os.path.join(os.path.dirname(__file__), "backoff_test.py"),
           encoding="utf-8").read()
head = src.split('print("=" * 62)')[0]
g = {"__file__": "backoff_test.py", "__name__": "t"}
exec(compile(head, "t", "exec"), g)
Harness, open_field_far = g["Harness"], g["open_field_far"]
shift_pts, ff_motor, feed_imu = g["shift_pts"], g["ff_motor"], g["feed_imu"]

hr = Harness()
hr.set_pts(open_field_far())
hr.a._enter_recover(time.time(), hr._pts, "test")
rc = hr.a.recover
print("after enter: t0=%.3f until=%.3f now-t0=%.3f until-now=%.3f" %
      (rc["t0"], rc["until"], time.time() - rc["t0"], rc["until"] - time.time()))
hr.set_pts(shift_pts(open_field_far(), 0.02, 0.0))
ff_motor(hr)
print("after ff:    now-t0=%.3f until-now=%.3f" %
      (time.time() - rc["t0"], rc["until"] - time.time()))
feed_imu(hr, 0.20, n=60, span=0.45)
now = time.time()
hist = hr.SH["imu_hist"]
ok = [a for t, a in hist
      if t >= rc["t0"] + AC.BACK_MOTOR_SETTLE_S
      and 0.0 <= now - t <= AC.BACK_MOTOR_CHECK_S]
print("hist n=%d  eligible n=%d  elapsed=%.3f" % (len(hist), len(ok), now - rc["t0"]))
print("t0+SETTLE=%.3f  hist span [%.3f, %.3f]  now=%.3f" %
      (rc["t0"] + AC.BACK_MOTOR_SETTLE_S, hist[0][0], hist[-1][0], now))
hr.tick(ext=(0.20, 0.0), raw=True)
print("recover=", hr.a.recover)
print("recover_last=", hr.a.recover_last)
print("block=", hr.a.block)
print("logs=", hr.logs[-4:])
