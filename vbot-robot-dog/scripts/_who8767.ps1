# 盯 60 秒：谁在往 dog_voice(8767) 发请求
$deadline = (Get-Date).AddSeconds(60)
$seen = @{}
Write-Host "开始监视 127.0.0.1:8767 的入站连接（60 秒）..."
while ((Get-Date) -lt $deadline) {
    $conns = Get-NetTCPConnection -State Established -ErrorAction SilentlyContinue |
             Where-Object { $_.LocalPort -eq 8767 -or $_.RemotePort -eq 8767 }
    foreach ($c in $conns) {
        $key = "$($c.LocalPort)<-$($c.RemotePort)|pid=$($c.OwningProcess)"
        # 8767 是 tunnel_guard 监听，真正的客户端是 LocalPort 高位的那个
        $client = $conns | Where-Object { $_.RemotePort -eq 8767 } | Select-Object -First 1
        if ($client) {
            $p = Get-CimInstance Win32_Process -Filter "ProcessId=$($client.OwningProcess)" -ErrorAction SilentlyContinue
            $k2 = "pid=$($client.OwningProcess) name=$($p.Name) cmd=$($p.CommandLine)"
            if (-not $seen.ContainsKey($k2)) {
                $seen[$k2] = (Get-Date).ToString('HH:mm:ss')
                Write-Host "  [$((Get-Date).ToString('HH:mm:ss'))] $k2"
            }
        }
    }
    Start-Sleep -Milliseconds 400
}
Write-Host "=== 小结 ==="
if ($seen.Count -eq 0) { Write-Host "60 秒内没有客户端连 8767（说明触发者在狗上或已退出）" }
else { $seen.GetEnumerator() | ForEach-Object { Write-Host "  首次 $($_.Value) : $($_.Key)" } }
