# 本地两件套：SSH 隧道 + 巡逻大脑。用 Start-Process 脱离当前作业，避免被控制台中断带走。
$ErrorActionPreference = "SilentlyContinue"
$root = Split-Path $PSScriptRoot -Parent
$rd   = Join-Path $root "robot_dog\robot_dog"

# 1) 隧道
$hasTunnel = $false
try {
  $c = New-Object System.Net.Sockets.TcpClient
  $c.Connect("127.0.0.1", 8766); $hasTunnel = $c.Connected; $c.Close()
} catch {}
if (-not $hasTunnel) {
  Start-Process ssh -ArgumentList '-o','ConnectTimeout=8','-o','ServerAliveInterval=15',
    '-o','ServerAliveCountMax=4','-o','ExitOnForwardFailure=yes','-N',
    '-L','8766:127.0.0.1:8766','dog' -WindowStyle Hidden
  Start-Sleep -Seconds 4
}

# 2) 大脑
$hasBrain = $false
try {
  $c = New-Object System.Net.Sockets.TcpClient
  $c.Connect("127.0.0.1", 8770); $hasBrain = $c.Connected; $c.Close()
} catch {}
if (-not $hasBrain) {
  # 密钥不入仓（审计#3）：从 %USERPROFILE%\.dog_dev_key 读，已设置的环境变量优先
  if (-not $env:OPENDEV_KEY) {
    $kf = Join-Path $env:USERPROFILE ".dog_dev_key"
    if (Test-Path $kf) { $env:OPENDEV_KEY = (Get-Content $kf -Raw).Trim() }
  }
  if (-not $env:OPENDEV_KEY) { Write-Error "缺少 OPENDEV_KEY（环境变量或 %USERPROFILE%\.dog_dev_key）"; exit 1 }
  $env:DOG_URL = "http://127.0.0.1:8766"
  $env:LLM_MODEL = "gpt-6-astra"
  $env:DOG_MAP_DIR = "$rd\map_real"
  $env:PYTHONIOENCODING = "utf-8"
  $env:PYTHONUNBUFFERED = "1"
  Start-Process python -ArgumentList "dog_patrol.py","--port","8770" -WorkingDirectory $rd `
    -WindowStyle Hidden -RedirectStandardOutput "$root\patrol_out.log" `
    -RedirectStandardError "$root\patrol_err.log"
  Start-Sleep -Seconds 5
}

foreach ($p in 8766, 8770) {
  $ok = $false
  try {
    $c = New-Object System.Net.Sockets.TcpClient
    $c.Connect("127.0.0.1", $p); $ok = $c.Connected; $c.Close()
  } catch {}
  Write-Output "port${p}=$ok"
}
