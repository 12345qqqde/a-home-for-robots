# 一键重连：隧道(8766/8767) + 大屏(8900) + 量子(8911) + 大脑(8920)
$ErrorActionPreference = "SilentlyContinue"
$root = "D:\视觉抓取"
$py310 = "C:\Users\sunjunjie\AppData\Local\Programs\Python\Python310\python.exe"
$py314 = "C:\Users\sunjunjie\AppData\Local\Programs\Python\Python314\python.exe"
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUNBUFFERED = "1"
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"

function Port-Up($p) {
  try { $c = New-Object System.Net.Sockets.TcpClient; $c.Connect("127.0.0.1", $p); $ok = $c.Connected; $c.Close(); return $ok } catch { return $false }
}

# 1) 隧道守护 8766 / 8767
foreach ($p in 8766, 8767) {
  if (-not (Port-Up $p)) {
    Start-Process $py310 -ArgumentList "$root\scripts\tunnel_guard.py", "--port", "$p" -WorkingDirectory $root -WindowStyle Hidden
    Write-Output "guard $p started"
  } else { Write-Output "guard $p already up" }
}
Start-Sleep -Seconds 6

# 2) 大屏 inspect 8900
if (-not (Port-Up 8900)) {
  $env:PORT = "8900"
  Start-Process $py310 -ArgumentList "$root\inspect\server.py" -WorkingDirectory "$root\inspect" -WindowStyle Hidden -RedirectStandardOutput "$root\inspect\server_out.log" -RedirectStandardError "$root\inspect\server_err.log"
  Write-Output "inspect 8900 started"
} else { Write-Output "inspect 8900 already up" }

# 3) 量子 8911 (Python314 有 metis_sdk)
if (-not (Port-Up 8911)) {
  $k = [Environment]::GetEnvironmentVariable("METIS_API_KEY", "User")
  if ($k) { $env:METIS_API_KEY = $k }
  Start-Process $py314 -ArgumentList "$root\percept\quantum_api.py" -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput "$root\percept\quantum_out.log" -RedirectStandardError "$root\percept\quantum_err.log"
  Write-Output "quantum 8911 started (key len $($k.Length))"
} else { Write-Output "quantum 8911 already up" }

# 4) 大脑 8920
if (-not (Port-Up 8920)) {
  $env:DOG_URL = "http://127.0.0.1:8766"
  $env:DOG_VOICE = "http://127.0.0.1:8767"
  $env:DOG_NO_LLM = "1"
  Start-Process $py310 -ArgumentList "$root\percept\dog_brain.py" -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput "$root\percept\brain.log" -RedirectStandardError "$root\percept\brain.err"
  Write-Output "brain 8920 started"
} else { Write-Output "brain 8920 already up" }

Start-Sleep -Seconds 6
foreach ($p in 8766, 8767, 8900, 8911, 8920) { Write-Output "port$p=$(Port-Up $p)" }
