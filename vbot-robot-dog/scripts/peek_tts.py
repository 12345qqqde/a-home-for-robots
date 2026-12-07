# -*- coding: utf-8 -*-
src = open(r"D:\视觉抓取\robot_dog\robot_dog\dog_patrol.py", encoding="utf-8").read()
i = src.find('"name": "tts"')
print(src[i - 150:i + 600])
