# Start the whole "realtime interaction" stack.
# Idempotent: a port that is already listening is skipped.
#
# CRITICAL: every service is launched through Win32_Process.Create (WMI), NOT Start-Process.
# Start-Process makes the (dying) pwsh process the parent, and the child is torn down with it
# the moment the launching shell exits - that was the real cause of "everything went down again".
# WMI-created processes are parented to the WMI service and survive independently.
#
# Usage: powershell -File scripts\start_interaction.ps1
# NOTE: keep this file ASCII-only. Without a UTF-8 BOM, PowerShell 5.1 reads it as GBK
#       and mangles CJK, which turns into a hard parse error.
$ErrorActionPreference = "SilentlyContinue"
$root  = "D:\视觉抓取"
$py310 = "C:\Users\sunjunjie\AppData\Local\Programs\Python\Python310\python.exe"
$py314 = "C:\Users\sunjunjie\AppData\Local\Programs\Python\Python314\python.exe"

function Port-Up($p) {
  try { $c = New-Object System.Net.Sockets.TcpClient; $c.Connect("127.0.0.1", $p); $ok = $c.Connected; $c.Close(); return $ok } catch { return $false }
}

# Boot <name> <port> <workdir> <logfile> <errfile> <env "K=V;K=V"> <exe> <args...>
function Boot($name, $port, $wd, $log, $err, $envs, $exe, $argv) {
  if (Port-Up $port) { Write-Host ("  [skip]  {0,-14} :{1}" -f $name, $port); return }
  $set = "set PYTHONIOENCODING=utf-8&& set PYTHONUNBUFFERED=1&& "
  foreach ($e in ($envs -split ';')) {
    if ($e.Trim() -ne "") { $set += "set $($e.Trim())&& " }
  }
  $line = 'cmd.exe /c "' + $set + 'cd /d ' + $wd + '&& ' + $exe + ' ' + $argv +
          ' > ' + $log + ' 2> ' + $err + '"'
  $r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $line }
  if ($r.ReturnValue -eq 0) {
    Write-Host ("  [start] {0,-14} :{1}  pid={2}" -f $name, $port, $r.ProcessId)
  } else {
    Write-Host ("  [FAIL]  {0,-14} :{1}  rc={2}" -f $name, $port, $r.ReturnValue)
  }
}

Write-Host "== 1. ssh tunnels :8766 :8767 =="
foreach ($p in 8766, 8767) {
  Boot "tunnel$p" $p $root "D:\视觉抓取\tunnel_$p.log" "D:\视觉抓取\tunnel_${p}_err.log" "" `
       $py310 "scripts\tunnel_guard.py --port $p"
}
Start-Sleep -Seconds 10

Write-Host "== 2. vision + twin =="
Boot "stereo_recv" 8781 "$root\inspect" "$root\inspect\recv_out.log" "$root\inspect\recv_err.log" "" `
     $py310 "stereo_receiver.py --port 8781 --listen 9110"

Boot "inspect" 8900 "$root\inspect" "$root\inspect\server_out.log" "$root\inspect\server_err.log" `
     "PORT=8900;STREAM=http://127.0.0.1:8781;DOG=http://127.0.0.1:8766" `
     $py310 "server.py"

Boot "mesher" 8912 "$root\inspect" "$root\inspect\mesh_out.log" "$root\inspect\mesh_err.log" "" `
     $py310 "mesher.py"

Write-Host "== 3. autonomy =="
$key = ""
$kf = Join-Path $env:USERPROFILE ".dog_dev_key"
if (Test-Path $kf) { $key = (Get-Content $kf -Raw).Trim() }

Boot "dog_patrol" 8770 "$root\robot_dog\robot_dog" "$root\patrol_out.log" "$root\patrol_err.log" `
     "DOG_URL=http://127.0.0.1:8766;LLM_MODEL=gpt-6-astra;OPENDEV_KEY=$key" `
     $py310 "dog_patrol.py --port 8770"

Boot "l2_brain" 8771 "$root\robot_dog\robot_dog" "$root\l2_out.log" "$root\l2_err.log" `
     "DOG_URL=http://127.0.0.1:8766" `
     $py310 "l2_brain.py"

Write-Host "== 4. interaction =="
# Frame source MUST be the local push receiver (28ms). Going through the dog collector
# at 8766 takes ~417ms per frame and frequently times out, which starves the vision loop.
Boot "gpt_eyes" 8910 $root "$root\percept\eyes_out.log" "$root\percept\eyes_err.log" `
     "DOG_FRAME_URL=http://127.0.0.1:8781/api/left.jpg;DOG_CHAT_URL=http://127.0.0.1:8767/api/chat" `
     $py310 "percept\gpt_eyes.py"

Boot "dog_brain" 8920 $root "$root\percept\brain_out.log" "$root\percept\brain_err.log" `
     "DOG_URL=http://127.0.0.1:8766;DOG_VOICE=http://127.0.0.1:8767" `
     $py310 "percept\dog_brain.py"

Write-Host "== 5. quantum =="
$mk = [Environment]::GetEnvironmentVariable("METIS_API_KEY", "User")
Boot "quantum" 8911 $root "$root\percept\quantum_out.log" "$root\percept\quantum_err.log" `
     "OPENBLAS_NUM_THREADS=1;OMP_NUM_THREADS=1;METIS_API_KEY=$mk" `
     $py314 "percept\quantum_api.py"

Start-Sleep -Seconds 12

# The autonomy + interaction loops are opt-in: they are started as server processes but
# stay idle until explicitly switched on, so a restart never makes the dog walk off on its own.
Write-Host "== 6. enable loops =="
foreach ($u in "http://127.0.0.1:8771/api/start", "http://127.0.0.1:8920/api/start") {
  try {
    $r = Invoke-WebRequest $u -Method POST -Body ([System.Text.Encoding]::UTF8.GetBytes('{}')) `
         -ContentType "application/json" -TimeoutSec 20 -UseBasicParsing
    Write-Host ("  OK   {0}  {1}" -f $u, $r.Content)
  } catch { Write-Host ("  SKIP {0}  {1}" -f $u, $_.Exception.Message) }
}

Write-Host ""
Write-Host "== health =="
$tg = @(
  @{n="dog_collect"; u="http://127.0.0.1:8766/api/health"},
  @{n="dog_voice";   u="http://127.0.0.1:8767/api/health"},
  @{n="stereo_recv"; u="http://127.0.0.1:8781/api/health"},
  @{n="inspect";     u="http://127.0.0.1:8900/api/health"},
  @{n="img_stream";  u="http://127.0.0.1:8901/api/health"},
  @{n="mesher";      u="http://127.0.0.1:8912/api/health"},
  @{n="dog_patrol";  u="http://127.0.0.1:8770/api/patrol"},
  @{n="l2_brain";    u="http://127.0.0.1:8771/api/brain"},
  @{n="gpt_eyes";    u="http://127.0.0.1:8910/api/health"},
  @{n="dog_brain";   u="http://127.0.0.1:8920/api/state"},
  @{n="quantum";     u="http://127.0.0.1:8911/api/health"}
)
foreach ($t in $tg) {
  try {
    $r = Invoke-WebRequest -Uri $t.u -TimeoutSec 8 -UseBasicParsing
    $b = $r.Content; if ($b.Length -gt 92) { $b = $b.Substring(0, 92) }
    Write-Host ("  OK   {0,-12} {1}" -f $t.n, $b)
  } catch {
    Write-Host ("  DOWN {0,-12} {1}" -f $t.n, $_.Exception.Message)
  }
}
