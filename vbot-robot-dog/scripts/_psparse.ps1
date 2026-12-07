$errs = $null
$null = [System.Management.Automation.Language.Parser]::ParseFile($env:PS1_PATH, [ref]$null, [ref]$errs)
if ($errs) {
    $errs | Select-Object -First 8 | ForEach-Object { "{0}: line {1} col {2} :: {3}" -f $_.Message, $_.Extent.StartLineNumber, $_.Extent.StartColumnNumber, $_.Extent.Text }
} else { 'PARSE OK' }
