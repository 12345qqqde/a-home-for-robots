$env:DOG_URL   = "http://127.0.0.1:18766"
$env:PATROL_URL= "http://127.0.0.1:8770"
Start-Process -FilePath "py" -ArgumentList "-3.10","server.py" -WorkingDirectory "D:\视觉抓取\bigscreen" -RedirectStandardOutput "D:\视觉抓取\bigscreen\out.log" -RedirectStandardError "D:\视觉抓取\bigscreen\err.log" -WindowStyle Hidden
Start-Sleep -Seconds 3
Write-Host "bigscreen -> http://127.0.0.1:8775/"
