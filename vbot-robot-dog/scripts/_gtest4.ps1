param()
Add-Type -AssemblyName System.Speech
$zh = [Globalization.CultureInfo]::GetCultureInfo('zh-CN')
function Test-G($label, $builder) {
  $rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine $zh
  $g = [System.Speech.Recognition.Grammar]::new($builder)
  $rec.LoadGrammar($g)
  $e = $rec.EmulateRecognize('你好小狗报一下状态')
  if ($e) { Write-Host ("$label TEXT=" + $e.Text) } else { Write-Host "$label NO_MATCH" }
  $rec.Dispose()
}
$b1 = New-Object System.Speech.Recognition.GrammarBuilder
$b1.Append('你好小狗报一下状态')
Test-G 'literal' $b1
$b2 = New-Object System.Speech.Recognition.GrammarBuilder
$b2.Culture = $zh
$c2 = [System.Speech.Recognition.Choices]::new([string[]]@('你好小狗报一下状态','站起'))
$b2.Append($c2)
Test-G 'choices-noculture' $b2
$b3 = New-Object System.Speech.Recognition.GrammarBuilder
$b3.Culture = $zh
foreach ($p in @('你好小狗报一下状态','站起')) { $b3.Append($p) }
Test-G 'append-multi' $b3