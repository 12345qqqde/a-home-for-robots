# 启动「量子算力 · Metis」大屏接口（端口 8911）
# 密钥已写入用户级环境变量 METIS_API_KEY；本脚本负责重启 + 自检。
$ErrorActionPreference = 'Stop'
$key = [Environment]::GetEnvironmentVariable('METIS_API_KEY', 'User')
if (-not $key) { Write-Error '缺少 METIS_API_KEY（用户级环境变量）'; exit 1 }

Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -like '*quantum_api*' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Sleep -Seconds 1

$env:METIS_API_KEY = $key
$env:OPENBLAS_NUM_THREADS = '1'   # 本机内存紧张，不设会 OpenBLAS 分配失败
$env:OMP_NUM_THREADS = '1'
$env:PYTHONIOENCODING = 'utf-8'

Start-Process -FilePath 'C:\Users\sunjunjie\AppData\Local\Programs\Python\Python314\python.exe' `
  -ArgumentList '-u', 'D:\视觉抓取\percept\quantum_api.py' `
  -WorkingDirectory 'D:\视觉抓取\percept' -WindowStyle Hidden
Start-Sleep -Seconds 8

py -3 -c "import json,urllib.request;print(json.load(urllib.request.urlopen('http://127.0.0.1:8911/api/health',timeout=10)))"
Write-Output '大屏卡片: http://127.0.0.1:8900/   评委页: http://127.0.0.1:8911/metis.html'
