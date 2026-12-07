#!/usr/bin/env bash
# 下载语音模型到 $XGDUCK_ROOT/models（约 1.3 GB，不入 git 仓库）。
# 用法：bash scripts/download_models.sh
set -euo pipefail

ROOT="${XGDUCK_ROOT:-/home/sunrise/duck_s100}"
DEST="$ROOT/models"
mkdir -p "$DEST"
cd "$DEST"

fetch() {
  local url="$1" out="$2"
  if [ -d "$out" ]; then
    echo "[skip] $out 已存在"
    return
  fi
  echo "[get ] $out"
  curl -L --fail -o "$out.tar.bz2" "$url"
  tar xjf "$out.tar.bz2"
  rm -f "$out.tar.bz2"
}

# 离线语音识别（vosk 中文小模型，约 42 MB）
fetch "https://alphacephei.com/vosk/models/vosk-model-small-cn-0.22.zip" "vosk-model-small-cn-0.22" || true

# 多语种识别（sherpa-onnx SenseVoice）
fetch "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17.tar.bz2" \
      "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17"

# 离线语音合成（vits-melo-tts 中英）
fetch "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-melo-tts-zh_en.tar.bz2" \
      "vits-melo-tts-zh_en"

echo
echo "完成。当前 models 目录："
ls -1 "$DEST"
echo
echo "piper-zh 模型请按项目实际使用的版本放到 $DEST/piper-zh/"
