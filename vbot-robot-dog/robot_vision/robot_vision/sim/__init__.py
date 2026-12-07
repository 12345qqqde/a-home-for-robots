"""离线仿真入口。

用 __getattr__ 延迟导入，避免 `python -m robot_vision.sim.pipeline` 时
包初始化先把 pipeline 载入 sys.modules 触发 runpy 警告。
"""

from .synthetic import SyntheticBlock, SyntheticScene, make_scene

__all__ = ["PipelineReport", "SyntheticBlock", "SyntheticScene", "make_scene", "run"]


def __getattr__(name):
    if name in ("PipelineReport", "run"):
        from . import pipeline

        return getattr(pipeline, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
