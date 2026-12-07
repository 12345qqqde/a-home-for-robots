# 重启笔记本侧全部服务 + 确保两条独立 SSH 隧道
# 用法: pwsh -File scripts\restart_laptop.ps1
$ErrorActionPreference = "SilentlyContinue"
$env:PYTHONIOENCODING = "utf-8"
# 密钥不入仓（审计#3）：环境变量优先，否则 %USERPROFILE%\.dog_dev_key
if (-not $env:OPENDEV_KEY) {
  $kf = Join-Path $env:USERPROFILE ".dog_dev_key"
  if (Test-Path $kf) { $env:OPENDEV_KEY = (Get-Content $kf -Raw).Trim() }
}
if (-not $env:OPENDEV_KEY) { Write-Error "缺少 OPENDEV_KEY（环境变量或 %USERPROFILE%\.dog_dev_key）"; exit 1 }
$env:DOG_URL = "http://127.0.0.1:8766"
$env:DOG = "http://127.0.0.1:8766"
$env:STREAM = "http://127.0.0.1:18769"
$root = "D:\视觉抓取"

function Ensure-Tunnel($local, $remote, $tag) {
  $c = Get-NetTCPConnection -LocalPort $local -State Listen -ErrorAction SilentlyContinue
  if ($c) { Write-Host "tunnel $local already up"; return }
  Start-Process -FilePath "ssh" -ArgumentList @(
    "-N","-o","ExitOnForwardFailure=yes","-o","ServerAliveInterval=5",
    "-o","ServerAliveCountMax=3","-o","BatchMode=yes",
    "-L","${local}:127.0.0.1:${remote}","dog") -WindowStyle Hidden
  Write-Host "tunnel $local -> dog:$remote started ($tag)"
}
Ensure-Tunnel 8766 8766 "control"
Ensure-Tunnel 18769 8769 "video"
Start-Sleep -Seconds 3

function Restart-Py($port, $script, $logname) {
  $c = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
  if ($c) { $c | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force } ; Start-Sleep -Seconds 2 }
  Start-Process -FilePath "python" -ArgumentList $script -WorkingDirectory $root `
    -RedirectStandardOutput "$root\inspect\_$logname.log" `
    -RedirectStandardError "$root\inspect\_$logname.err" -WindowStyle Hidden
  Write-Host "started $script on :$port"
}
Restart-Py 8900 "inspect\server.py" "out"
Restart-Py 8771 "robot_dog\robot_dog\l2_brain.py" "l2"
Start-Sleep -Seconds 5

foreach ($u in @("http://127.0.0.1:8900/","http://127.0.0.1:8771/api/brain","http://127.0.0.1:8766/api/health")) {
  try {
    $t = Get-Date
    $r = Invoke-WebRequest -Uri $u -TimeoutSec 20 -UseBasicParsing
    Write-Host ("OK  {0}  {1}ms  {2}B" -f $u, [int]((Get-Date)-$t).TotalMilliseconds, $r.RawContentLength)
  } catch { Write-Host ("FAIL {0}  {1}" -f $u, $_.Exception.Message) }
}