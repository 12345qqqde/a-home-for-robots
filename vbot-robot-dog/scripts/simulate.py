"""离线链路演示入口：python scripts/simulate.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "robot_vision"))

from robot_vision.sim.pipeline import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
