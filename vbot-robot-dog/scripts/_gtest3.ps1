param()
Add-Type -AssemblyName System.Speech
$zh = [Globalization.CultureInfo]::GetCultureInfo('zh-CN')
$rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine $zh
$phrases = @('你好小狗报一下状态','你好小狗站起','站起','报一下状态','前进半米')
$c = [System.Speech.Recognition.Choices]::new($zh, [string[]]$phrases)
$b = New-Object System.Speech.Recognition.GrammarBuilder
$b.Culture = $zh
Write-Host ("builder culture=" + $b.Culture)
$b.Append($c)
$g = [System.Speech.Recognition.Grammar]::new($b)
Write-Host ("grammar culture=" + $g.Culture.Name)
$rec.LoadGrammar($g)
$e = $rec.EmulateRecognize('你好小狗报一下状态')
if ($e) { Write-Host ("EMU TEXT=" + $e.Text + " CONF=" + $e.Confidence) } else { Write-Host 'EMU NO_MATCH' }
$rec.SetInputToWaveFile('D:\视觉抓取\_test_speech.wav')
$r = $rec.Recognize([TimeSpan]::FromSeconds(30))
if ($r) { Write-Host ("AUDIO TEXT=" + $r.Text + " CONF=" + $r.Confidence) } else { Write-Host 'AUDIO NO_MATCH' }
$rec.Dispose()