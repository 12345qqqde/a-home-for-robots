#!/bin/bash
echo "=== 外网连通性 ==="
timeout 6 curl -s -o /dev/null -w "pypi-tuna: %{http_code}\n" https://pypi.tuna.tsinghua.edu.cn/simple/ 2>&1
timeout 6 curl -s -o /dev/null -w "pypi-aliyun: %{http_code}\n" https://mirrors.aliyun.com/pypi/simple/ 2>&1

echo
echo "=== pip 版本 ==="
python3 -m pip --version 2>&1 | head -2

echo
echo "=== 尝试装 zenoh（只下载不安装，看能不能拿到包）==="
timeout 90 python3 -m pip download eclipse-zenoh --no-deps -d /tmp/zenohpkg \
  -i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn 2>&1 | tail -8
ls -la /tmp/zenohpkg 2>/dev/null | head -5
