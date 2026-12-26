param([Parameter(Mandatory=$true)][string]$Path)
$t = [System.IO.File]::ReadAllText($Path, [System.Text.Encoding]::UTF8)
Set-Clipboard -Value $t
Write-Output "clipboard set, chars=$($t.Length)"
