#!/bin/bash
set -e
echo "=== 安装 eclipse-zenoh ==="
python3 -m pip install --user --no-deps /tmp/zenohpkg/eclipse_zenoh-1.10.2-cp39-abi3-manylinux_2_28_aarch64.whl 2>&1 | tail -5

echo
echo "=== 验证 import ==="
python3 -c "import zenoh; print('zenoh', zenoh.__version__ if hasattr(zenoh,'__version__') else 'OK')"

echo
echo "=== zenoh 配置里的 connect 端点 ==="
grep -n -A3 -i 'connect\|endpoint' /opt/vita/aorta/edu/edu_session.json5 2>/dev/null | head -25
