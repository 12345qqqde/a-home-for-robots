param()
Add-Type -AssemblyName System.Speech
$zh = [Globalization.CultureInfo]::GetCultureInfo('zh-CN')
$rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine $zh
Write-Host ("recognizer=" + $rec.RecognizerInfo.Name + " culture=" + $rec.RecognizerInfo.Culture.Name)
$phrases = @('你好小狗报一下状态','你好小狗站起','站起','报一下状态')
$c = [System.Speech.Recognition.Choices]::new($zh, [string[]]$phrases)
$b = New-Object System.Speech.Recognition.GrammarBuilder
$b.Culture = $zh
$b.Append($c)
$g = [System.Speech.Recognition.Grammar]::new($b)
Write-Host ("grammar culture=" + $g.Culture.Name)
$rec.LoadGrammar($g)
$rec.SetInputToWaveFile('D:\视觉抓取\_test16k.wav')
$r = $rec.Recognize([TimeSpan]::FromSeconds(30))
if ($r) { Write-Host ("TEXT=" + $r.Text + " CONF=" + $r.Confidence) } else { Write-Host 'NO_MATCH' }
$rec.Dispose()