#!/bin/bash
# 找「我出不去了/救救我」这类语音是不是固件自带的安全播报
for d in /opt/vita /userdata/vbot /app /oem /usr/share; do
  [ -d "$d" ] || continue
  grep -rlI --include='*.json' --include='*.yaml' --include='*.yml' --include='*.txt' --include='*.xml' --include='*.conf' --include='*.csv' \
    -e '救救' -e '出不去' -e '被困' -e '卡住' "$d" 2>/dev/null | head -20
done
echo "---- audio assets ----"
find /opt/vita /oem /app /userdata -maxdepth 6 \( -name '*.wav' -o -name '*.mp3' -o -name '*.pcm' -o -name '*.opus' \) 2>/dev/null | head -40
echo "---- speech cfg ----"
find /opt/vita /oem /app -maxdepth 6 -iname '*speech*' -o -maxdepth 6 -iname '*tts*' -o -maxdepth 6 -iname '*voice*' 2>/dev/null | head -30
