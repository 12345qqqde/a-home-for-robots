param()
Add-Type -AssemblyName System.Speech
$zh = [Globalization.CultureInfo]::GetCultureInfo('zh-CN')
$rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine $zh

$wakes = @("你好小狗", "小狗", "嘿小狗", "你好机器狗")

function Load-CmdGrammar([string[]]$phrases, [string]$name) {
    $all = New-Object System.Collections.Generic.List[string]
    foreach ($p in $phrases) {
        if (-not $p) { continue }
        $all.Add($p) | Out-Null
        foreach ($w in $wakes) { $all.Add($w + $p) | Out-Null }
    }
    $choices = [System.Speech.Recognition.Choices]::new([string[]]$all.ToArray())
    $gb = New-Object System.Speech.Recognition.GrammarBuilder
    $gb.Culture = $zh
    $gb.Append($choices)
    $g = [System.Speech.Recognition.Grammar]::new($gb)
    $g.Name = $name
    $rec.LoadGrammar($g)
}

# 固定口令
Load-CmdGrammar @("站起", "站起来", "起来", "站好", "醒醒", "起身", "站立") "stand"
Load-CmdGrammar @("趴下", "躺下", "卧倒", "睡觉") "lie"
Load-CmdGrammar @("停下", "停", "别动", "站住", "定住", "不要动", "别走") "stop"
Load-CmdGrammar @("状态", "报告", "什么情况", "现在怎么样", "报一下状态", "好狗") "status"

# 纯唤醒词：先说"你好小狗"，再说口令（两步式）
$gbw = New-Object System.Speech.Recognition.GrammarBuilder
$gbw.Culture = $zh
$gbw.Append([System.Speech.Recognition.Choices]::new([string[]]$wakes))
$gw = [System.Speech.Recognition.Grammar]::new($gbw)
$gw.Name = "wakeonly"
$rec.LoadGrammar($gw)

# 平移：动词 + 数量 + 单位
$mv = @{
    "fwd"   = @("前进", "向前", "往前", "往前走", "向前走", "走过来", "过来", "靠近", "上来", "走")
    "back"  = @("后退", "往后", "退后", "往回", "回去", "退")
    "left"  = @("左移", "往左", "向左移", "向左走", "左边")
    "right" = @("右移", "往右", "向右移", "向右走", "右边")
}
$nums = @("", "半", "一", "两", "三", "四", "五", "1", "2", "3")
$units = @("米", "")
foreach ($k in $mv.Keys) {
    $ps = New-Object System.Collections.Generic.List[string]
    foreach ($v in $mv[$k]) {
        foreach ($n in $nums) {
            foreach ($u in $units) {
                if ($n -eq "" -and $u -eq "") { $ps.Add($v) | Out-Null }
                elseif ($n -ne "") { $ps.Add($v + $n + $u) | Out-Null }
            }
        }
    }
    Load-CmdGrammar $ps.ToArray() $k
}

# 转向：方向 + 角度 + 度
foreach ($dir in @("左", "右")) {
    $verbs = @(("{0}转" -f $dir), ("向{0}转" -f $dir), ("朝{0}转" -f $dir), ("转向{0}" -f $dir))
    $degs = @("", "15", "30", "45", "60", "90", "十五", "三十", "四十五", "九十")
    $du = @("度", "")
    $ps = New-Object System.Collections.Generic.List[string]
    foreach ($v in $verbs) {
        foreach ($d in $degs) {
            foreach ($u in $du) {
                if ($d -eq "" -and $u -eq "") { $ps.Add($v) | Out-Null }
                elseif ($d -ne "") { $ps.Add($v + $d + $u) | Out-Null }
            }
        }
    }
    Load-CmdGrammar $ps.ToArray() ("turn_" + $dir)
}

$rec.SetInputToWaveFile($env:ASR_WAV)
$r = $rec.Recognize([TimeSpan]::FromSeconds(30))
if ($r) {
    [Console]::Out.WriteLine("ASR||" + $r.Text + "||" + ([double]$r.Confidence).ToString("F3"))
} else {
    [Console]::Out.WriteLine("ASR||NONE||0")
}
$rec.Dispose()
