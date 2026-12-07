param()
Add-Type -AssemblyName System.Speech
$zh = [Globalization.CultureInfo]::GetCultureInfo('zh-CN')
$rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine $zh
$rec.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
$rec.SetInputToWaveFile($env:ASR_WAV)
$r = $rec.Recognize([TimeSpan]::FromSeconds(30))
if ($r) {
    [Console]::Out.WriteLine("DICT||" + $r.Text + "||" + ([double]$r.Confidence).ToString("F3"))
} else {
    [Console]::Out.WriteLine("DICT||NONE||0")
}
$rec.Dispose()
