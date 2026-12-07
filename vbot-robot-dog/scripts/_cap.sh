#!/usr/bin/env bash
echo "=== edu_surface raw_audio / audio ==="
grep -n -i -A4 "raw_audio_dump\|audio/play_pcm\|asr_result" /opt/vita/aorta/edu/edu_surface.json 2>/dev/null | head -40
echo "=== edu_session audio ==="
grep -n -i -A4 "raw_audio\|audio\|asr\|speech" /opt/vita/aorta/edu/edu_session.json5 2>/dev/null | head -40
echo "=== aplay devices ==="
ls /dev/snd 2>/dev/null | head
