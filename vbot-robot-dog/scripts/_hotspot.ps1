$ErrorActionPreference = "Stop"
[void][System.Reflection.Assembly]::LoadWithPartialName("System.Runtime.WindowsRuntime")
$tNET = [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
$tTM  = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]
$profiles = $tNET::GetConnectionProfiles()
foreach ($p in $profiles) {
  try {
    if ($p.IsWlanConnectionProfile) {
      Write-Output ("WLAN profile: " + $p.ProfileName)
      $mgr = $tTM::CreateFromConnectionProfile($p)
      Write-Output ("  state: " + $mgr.TetheringOperationalState)
      $cfg = $mgr.GetCurrentAccessPointConfiguration()
      Write-Output ("  ssid: " + $cfg.Ssid + "  pass: " + $cfg.Passphrase)
      $task = $mgr.StartTetheringAsync()
      Write-Output ("  async type: " + $task.GetType().FullName)
    }
  } catch { Write-Output ("  ERR: " + $_.Exception.Message) }
}
