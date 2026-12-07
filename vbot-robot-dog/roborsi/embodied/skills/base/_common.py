"""base skills 共用：从 state 取 Env 与 SDK，统一返回 (dict, Observation)。"""
from __future__ import annotations


def get_env(state):
    """RoboRSI 的 skill state 里通过 state.env 暴露 Env。"""
    env = getattr(state, "env", None)
    if env is None and isinstance(state, dict):
        env = state.get("env")
    if env is None:
        raise RuntimeError("skill state 里没有 env")
    return env


def get_sdk(state):
    return get_env(state).sdk


def snapshot(state):
    if hasattr(state, "env"):
        return state.env.take_snapshot()
    return state["env"].take_snapshot()


def fail(state, reason, **extra):
    return ({"ok": False, "reason": reason, **extra}, snapshot(state))


def ok(state, **fields):
    return ({"ok": True, "reason": None, **fields}, snapshot(state))
