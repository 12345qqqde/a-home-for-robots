#!/bin/bash
# 一键启动：自动注入图形会话环境，跑到板子的屏幕上。
#
# 用法：
#   ./run.sh                          全屏 + 自动脚本演示
#   ./run.sh --mode stdin             键盘敲触摸事件（SSH 里调试）
#   ./run.sh --windowed               窗口模式
#   ./run.sh --no-display             不显示表情，只看日志
#   ./run.sh --real-gpio 3 5 7        接真实电子皮肤（BOARD 编码引脚）
set -e
cd "$(dirname "$0")"

export PYTHONPATH=.

# ---- 图形会话环境 ----
# SSH 进来是 tty 会话，没有 WAYLAND_DISPLAY，表情窗口起不来。
# sunrise 的图形会话在 seat0/tty2，socket 是 /run/user/1000/wayland-0。
UID_NUM=$(id -u)
export XDG_RUNTIME_DIR="/run/user/${UID_NUM}"

if [ -z "$WAYLAND_DISPLAY" ]; then
  for w in "$XDG_RUNTIME_DIR"/wayland-*; do
    if [ -S "$w" ]; then
      export WAYLAND_DISPLAY="$(basename "$w")"
      break
    fi
  done
fi

# 没有 Wayland 就退回 X11
if [ -z "$WAYLAND_DISPLAY" ] && [ -e /tmp/.X11-unix/X0 ]; then
  export DISPLAY=:0
fi

echo "显示环境: XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-none} DISPLAY=${DISPLAY:-none}"

if [ -z "$WAYLAND_DISPLAY" ] && [ -z "$DISPLAY" ]; then
  echo "警告: 没找到图形会话，表情窗口会启动失败。"
  echo "      可以加 --no-display 只看日志，或确认屏幕已接好、GNOME 已登录。"
fi

exec python3 -m robot_touch.main "$@"
