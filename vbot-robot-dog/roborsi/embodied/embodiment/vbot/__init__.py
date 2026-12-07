"""Vbot 机器狗具身接入（RoboRSI）。"""
from .backend import VbotBackend, install
from .env import VbotEnv
from .sdk import VbotSDK

install()

__all__ = ["VbotBackend", "VbotEnv", "VbotSDK", "install"]
