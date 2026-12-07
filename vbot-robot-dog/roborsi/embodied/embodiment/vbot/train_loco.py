"""训练 Vbot 四足运动策略（SAC / PPO，CPU 可跑）。

配方依据：
  cagataydev/sac-unitree-go2-mujoco —— MacBook CPU 40min、8 env、1.74M 步 → 21m @1m/s
  （同场景下 PPO 500K 步只会站着不动，所以默认用 SAC）

用法：
    python3 -m roborsi.embodied.embodiment.vbot.train_loco --steps 200000 --envs 8
    python3 -m roborsi.embodied.embodiment.vbot.train_loco --algo ppo --steps 500000
    python3 -m roborsi.embodied.embodiment.vbot.train_loco --eval models/vbot_sac.zip
"""
from __future__ import annotations

import argparse
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


def make_world(out_dir: str = "/tmp/loco") -> str:
    from roborsi.embodied.embodiment.vbot.world_builder import WorldSpec, write_world

    # 平地训练场：只有地面和墙，不要障碍
    from roborsi.embodied.embodiment.vbot.world_builder import SCENARIOS

    SCENARIOS["_flat"] = WorldSpec("_flat", 20.0, 20.0, [], (0.0, 0.0, 0.0), (0.0, 0.0))
    path, _ = write_world("_flat", out_dir)
    return path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--algo", default="sac", choices=["sac", "ppo"])
    ap.add_argument("--steps", type=int, default=1_700_000)
    ap.add_argument("--envs", type=int, default=16)
    ap.add_argument("--out", default="/tmp/loco")
    ap.add_argument("--name", default="vbot_sac")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--eval", default=None, help="只评估已有模型")
    ap.add_argument("--eval-episodes", type=int, default=3)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    world = make_world(args.out)

    from roborsi.embodied.embodiment.vbot.loco_env import VbotLocoEnv

    if args.eval:
        from stable_baselines3 import SAC, PPO

        env = VbotLocoEnv(world, randomize_cmd=False)
        cls = SAC if args.algo == "sac" else PPO
        model = cls.load(args.eval, device="cpu")
        print("=" * 66)
        print(f"评估 {args.eval}")
        print("=" * 66)
        for ep in range(args.eval_episodes):
            obs, _ = env.reset(seed=args.seed + ep)
            dist0 = None
            tot, steps = 0.0, 0
            for _ in range(1000):
                act, _ = model.predict(obs, deterministic=True)
                obs, r, term, trunc, info = env.step(act)
                tot += r
                steps += 1
                if dist0 is None:
                    dist0 = (info["x"], info["y"])
                if term or trunc:
                    break
            dx = info["x"] - dist0[0]
            dy = info["y"] - dist0[1]
            print(f"  ep{ep}: 步数{steps}  奖励{tot:.1f}  "
                  f"位移 dx={dx:+.2f} dy={dy:+.2f}  末速 vx={info['vx']:+.2f}  "
                  f"高度{info['z']:.3f}  倾斜{info['tilt']:.1f}°")
        env.close()
        return 0

    from stable_baselines3 import SAC, PPO
    from stable_baselines3.common.callbacks import CheckpointCallback
    from stable_baselines3.common.monitor import Monitor
    from stable_baselines3.common.vec_env import SubprocVecEnv

    def mk(rank: int):
        def _f():
            # Monitor 才有 ep_rew_mean / ep_len_mean，否则日志里看不到学习曲线
            return Monitor(VbotLocoEnv(world, seed=args.seed + rank))
        return _f

    venv = SubprocVecEnv([mk(i) for i in range(args.envs)])
    # 定期存盘：跑 2 小时，中间失败不至于全丢
    ckpt_cb = CheckpointCallback(
        save_freq=max(1, 100_000 // args.envs),
        save_path=args.out, name_prefix=args.name)

    if args.algo == "sac":
        model = SAC("MlpPolicy", venv,
                    learning_rate=3e-4, buffer_size=300_000,
                    learning_starts=10_000, batch_size=256,
                    tau=0.005, gamma=0.99,
                    policy_kwargs=dict(net_arch=[256, 256]),
                    seed=args.seed, device="cpu", verbose=1)
    else:
        model = PPO("MlpPolicy", venv, learning_rate=3e-4, n_steps=2048,
                    batch_size=256, n_epochs=10, seed=args.seed,
                    device="cpu", verbose=1)

    ckpt = os.path.join(args.out, f"{args.name}.zip")
    print("=" * 66)
    print(f"训练 {args.algo.upper()}  步数 {args.steps}  并行环境 {args.envs}")
    print(f"世界 {world}")
    print("=" * 66)
    t0 = time.time()
    model.learn(total_timesteps=args.steps, progress_bar=False,
                callback=ckpt_cb)
    model.save(ckpt)
    print(f"\n训练完成，用时 {(time.time()-t0)/60:.1f} 分钟 → {ckpt}")
    venv.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
