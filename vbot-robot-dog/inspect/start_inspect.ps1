# VBOT 实景巡检环境 一键启动
# 用法: powershell -ExecutionPolicy Bypass -File D:\视觉抓取\inspect\start_inspect.ps1
$ErrorActionPreference = "Continue"
$py = "C:\Users\sunjunjie\AppData\Local\Programs\Python\Python310\python.exe"
$root = "D:\视觉抓取"
$ssh = "C:\Windows\System32\OpenSSH\ssh.exe"

function Test-Port([int]$p) {
  try { $c = New-Object Net.Sockets.TcpClient; $c.Connect("127.0.0.1", $p); $c.Close(); return $true } catch { return $false }
}

# 1) 隧道 18766 -> dog:8766
if (Test-Port 18766) {
  Write-Host "[tunnel] 18766 已在监听" -ForegroundColor Green
} else {
  Write-Host "[tunnel] 重建 18766 -> dog:8766 ..." -ForegroundColor Yellow
  Start-Process -FilePath $ssh -ArgumentList "-N","-o","ServerAliveInterval=10","-o","ServerAliveCountMax=3","-o","ExitOnForwardFailure=yes","-o","ConnectTimeout=8","-L","18766:127.0.0.1:8766","dog" -WindowStyle Hidden
  $ok = $false
  foreach ($i in 1..12) {
    Start-Sleep -Milliseconds 800
    if (Test-Port 18766) { $ok = $true; break }
  }
  if (-not $ok) { Write-Host "[tunnel] 隧道未起来：检查狗是否在线 (ssh dog)" -ForegroundColor Red; exit 1 }
  Write-Host "[tunnel] OK" -ForegroundColor Green
}

# 2) 服务 8900
if (Test-Port 8900) {
  Write-Host "[server] 8900 已在监听" -ForegroundColor Green
} else {
  Write-Host "[server] 启动 inspect/server.py ..." -ForegroundColor Yellow
  $env:DOG = "http://127.0.0.1:18766"
  Start-Process -FilePath $py -ArgumentList "inspect\server.py" -WorkingDirectory $root -WindowStyle Hidden `
    -RedirectStandardOutput "$root\inspect\server.log" -RedirectStandardError "$root\inspect\server.err.log"
  foreach ($i in 1..15) {
    Start-Sleep -Milliseconds 800
    if (Test-Port 8900) { break }
  }
}

# 3) 状态
try {
  $st = (Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:8900/api/state" -TimeoutSec 6).Content | ConvertFrom-Json
  Write-Host ("[state] 姿态={0} 电量={1}% 点云={2} 延时={3}ms" -f $st.posture, $st.soc, $st.points, $st.latency_ms) -ForegroundColor Cyan
} catch {
  Write-Host "[state] 服务已启动但暂未取到狗数据（狗可能不在线）" -ForegroundColor Yellow
}
Write-Host ""
Write-Host "打开大屏:  http://127.0.0.1:8900/" -ForegroundColor Cyan
