#!/bin/bash
export PYTHONPATH=/tmp
export MUJOCO_GL=egl
cd /tmp
exec /tmp/mjv/bin/python -m roborsi.embodied.embodiment.vbot.train_loco \
  --algo sac --steps 1700000 --envs 16 --out /tmp/loco --name vbot_sac
