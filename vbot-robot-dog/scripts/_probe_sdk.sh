#!/bin/bash
echo '=== python 环境 ==='
python3 -c "import sys; print(sys.version); print('\n'.join(sys.path))"
echo '=== aorta 目录里的 py/c 模块 ==='
find /opt/vita/aorta -maxdepth 3 \( -name '*.so' -o -name '*sdk*' -o -name 'aorta*.py' -o -name 'setup.py' \) 2>/dev/null | head -30
echo '=== site-packages 里的 aorta 相关 ==='
python3 -c "
import site,os,glob
for d in site.getsitepackages()+[site.getusersitepackages()]:
    for p in glob.glob(os.path.join(d,'*aorta*'))+glob.glob(os.path.join(d,'*vita*')):
        print(p)
" 2>/dev/null
echo '=== 是否有 zenoh python ==='
python3 -c "import zenoh; print('zenoh OK', zenoh.__file__)" 2>&1 | head -3
echo '=== h265 编码器可用性 ==='
which ffmpeg gst-launch-1.0 2>/dev/null
echo '=== aorta 子命令 ==='
aorta --help 2>&1 | head -20
