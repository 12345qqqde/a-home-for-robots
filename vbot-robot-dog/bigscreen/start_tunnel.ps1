$log = "D:\视觉抓取\bigscreen\tunnel.log"
while ($true) {
  $ok = $false
  try { $ok = (Test-NetConnection -ComputerName 127.0.0.1 -Port 8766 -InformationLevel Quiet -WarningAction SilentlyContinue) } catch { $ok = $false }
  if (-not $ok) {
    Get-Process ssh -ErrorAction SilentlyContinue | ForEach-Object { try { Stop-Process -Id $_.Id -Force } catch {} }
    Start-Process -FilePath "ssh" -ArgumentList "-N","-o","ServerAliveInterval=15","-o","ServerAliveCountMax=3","-o","ExitOnForwardFailure=yes","-L","8766:127.0.0.1:8766","dog" -WindowStyle Hidden
    Add-Content -Path $log -Value ("{0} restart tunnel" -f (Get-Date -Format "HH:mm:ss"))
    Start-Sleep -Seconds 8
  } else {
    Start-Sleep -Seconds 10
  }
}
