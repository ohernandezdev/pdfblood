# The part of scripts/package_test_windows.sh that runs in PowerShell. It runs on Windows too, with the real program:
#   python scripts/package_server.py build/release 8000
#   powershell -File scripts/package_test_inside.ps1 http://127.0.0.1:8000 0.2.0
param([string] $At, [string] $Version)
$ErrorActionPreference = 'Stop'
$script:failed = 0
$folder = Join-Path $env:LOCALAPPDATA 'Programs\pdfblood'
$target = Join-Path $folder 'pdfblood.exe'
$code = Invoke-RestMethod "$At/releases/latest/download/install.ps1"
# a server that gives no text type gives bytes
if ($code -is [byte[]]) { $code = [Text.Encoding]::UTF8.GetString($code) }
$temporary = [IO.Path]::GetTempPath()
$windows = [IO.Path]::PathSeparator -eq ';'
# the PATH of this user as it is written; it is as before at the end
function Own { if ($windows) { (Get-Item HKCU:\Environment).GetValue('Path', '', 'DoNotExpandEnvironmentNames') } else { '' } }
$own = Own
if ($windows) {
    $kind = if ($own) { (Get-Item HKCU:\Environment).GetValueKind('Path') } else { 'ExpandString' }
    Set-ItemProperty HKCU:\Environment Path '%USERPROFILE%\some tools;C:\other' -Type ExpandString
}

function Check([string] $what, [scriptblock] $test) {
    $why = ''
    try { $good = & $test } catch { $good = $false; $why = $_.Exception.Message }
    if ($good) { "ok    install.ps1: $what" } else { "FAIL  install.ps1: $what $why"; $script:failed++ }
}
function Install([string] $from, [string] $number) {
    $env:PDFBLOOD_RELEASES = "$At$from"
    if ($number) { & ([scriptblock]::Create($code)) $number } else { Invoke-Expression $code }
}
function Refused([string] $words, [string] $from, [string] $number) {
    try { $null = Install $from $number } catch {
        if ($_.Exception.Message -match $words) { return $true }
        throw
    }
    $false
}
function Left { @(Get-ChildItem $temporary -Filter 'pdfblood-*').Count + @(Get-ChildItem $folder -Filter 'pdfblood-new-*' -ErrorAction SilentlyContinue).Count }

$start = $env:Path
$before = Test-Path (Split-Path -Parent $folder)
Check 'a changed archive is refused' { Refused 'checksum of .* is wrong' '/bad/releases' }
Check 'an archive that breaks off is refused' { Refused 'checksum of .* is wrong' '/cut/releases' }
Check 'a version that does not exist' { Refused 'cannot download' '/releases' '9.9.9' }
Check 'no version' { Refused 'is not a version' '/releases' '1;2' }
Check 'nothing is left of those' { (Left) -eq 0 -and -not (Test-Path $folder) -and (Test-Path (Split-Path -Parent $folder)) -eq $before }
$said = (Install '/releases' '') -join "`n"
Check 'installs' { (& $target --version) -eq "pdfblood $Version" }
Check 'says so' { $said -match "pdfblood $Version is installed" }
if ($windows) {
    Check 'the folder is in PATH, for this window too' { $said -match 'is in your PATH now' -and (Get-Command pdfblood).Source -eq $target }
    Check 'the rest of PATH is as it was written' { (Own) -eq "%USERPROFILE%\some tools;C:\other;$folder" -and (Get-Item HKCU:\Environment).GetValueKind('Path') -eq 'ExpandString' }
    Check 'nothing else is left in the environment' { -not @((Get-Item HKCU:\Environment).Property | Where-Object { $_ -like 'pdfblood*' }) }
    $null = Install '/releases' ''
    Check 'it is there once' { (Own) -eq "%USERPROFILE%\some tools;C:\other;$folder" }
    $line = ($said -split "`n" | Where-Object { $_ -match '^To remove it: ' }) -replace '^To remove it: ', ''
    Invoke-Expression $line
    Check 'the line that removes it does' { -not (Test-Path $folder) -and (Own) -eq '%USERPROFILE%\some tools;C:\other' }
    $env:Path = $start
    $env:PDFBLOOD_NO_PATH = '1'
    $said = (Install '/releases' '') -join "`n"
    $env:PDFBLOOD_NO_PATH = $null
    Check 'PDFBLOOD_NO_PATH leaves PATH alone' { $said -match 'is not in your PATH' -and (Own) -eq '%USERPROFILE%\some tools;C:\other' -and $env:Path -eq $start }
} else {
    Check 'and that the folder is not in PATH' { $said -match 'is not in your PATH' }
}
$said = (Install '/releases' "v$Version") -join "`n"
Check 'a version by its number, over the first' { $said -match 'was installed already' }
$old = $env:Path
$env:Path = $folder + [IO.Path]::PathSeparator + $old
$said = (Install '/releases' '') -join "`n"
Check 'says nothing of PATH when it is there' { $said -notmatch 'your PATH' }
$env:Path = $old
Check 'a failure leaves the old one' { (Refused 'checksum of .* is wrong' '/bad/releases') -and (& $target --version) -eq "pdfblood $Version" }
Check 'nothing is left over' { (Left) -eq 0 }
Remove-Item -Recurse $folder
Check 'removing it leaves nothing' { -not (Test-Path $folder) }
if ($windows) { if ($own) { Set-ItemProperty HKCU:\Environment Path $own -Type $kind } else { Remove-ItemProperty HKCU:\Environment Path } }
if ($script:failed) { "$($script:failed) checks failed"; exit 1 }
