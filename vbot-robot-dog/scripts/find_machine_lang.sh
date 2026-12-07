#!/bin/bash
# MACHINE_LANGUAGE_EVENT = 固件自己的「机器语」播报，找它的词表
echo "==== schema ===="
find /opt/vita -iname '*machine_language*' 2>/dev/null | head -20
echo "==== 词表/配置 ===="
grep -rlI -e 'machine_language' -e 'machineLanguage' /opt/vita /oem /app /userdata 2>/dev/null | head -20
echo "==== 中文短语（任何文本文件） ===="
grep -rlI -e '救' -e '出不去' -e '困' /opt/vita /oem /app /userdata/vbot 2>/dev/null | head -20
echo "==== 语音资源目录 ===="
find / -maxdepth 5 -type d \( -iname '*tts*' -o -iname '*audio*' -o -iname '*prompt*' -o -iname '*sound*' \) 2>/dev/null | grep -v proc | head -25
