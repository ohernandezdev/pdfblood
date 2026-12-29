<#
.SYNOPSIS
Installs pdfblood on Windows (x86-64), without administrator rights.

.DESCRIPTION
  irm https://github.com/ohernandezdev/pdfblood/releases/latest/download/install.ps1 | iex

or, for one version:

  & ([scriptblock]::Create((irm https://github.com/ohernandezdev/pdfblood/releases/latest/download/install.ps1))) 0.2.0

It downloads the archive from the project's releases on GitHub, checks it against the release's list of checksums, and puts one
file in %LOCALAPPDATA%\Programs\pdfblood, or in the folder that PDFBLOOD_INSTALL_DIR names. That folder goes into your own PATH, for
this window too; `$env:PDFBLOOD_NO_PATH = 1` before the command, or -NoPath, leaves PATH alone. Run it again to update. When anything
goes wrong, all is as before. PDFBLOOD_RELEASES names another place with the same files, for a mirror or a test.
#>
param([string] $Version = 'latest', [switch] $NoPath)

function Install-Pdfblood([string] $Version, [bool] $NoPath) {
    $ErrorActionPreference = 'Stop'
    # the progress bar of Windows PowerShell makes downloads many times slower
    $ProgressPreference = 'SilentlyContinue'
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    $releases = if ($env:PDFBLOOD_RELEASES) { $env:PDFBLOOD_RELEASES } else { 'https://github.com/ohernandezdev/pdfblood/releases' }
    $Version = $Version -replace '^v', ''
    if ($Version -eq 'latest') {
        $from = "$releases/latest/download"
    } elseif ($Version -match '^\d+(\.\d+)+$') {
        $from = "$releases/download/v$Version"
    } else {
        throw "pdfblood was not installed: '$Version' is not a version; give one such as 0.2.0, or nothing for the latest"
    }

    # a 32-bit shell says x86 and keeps the kind of the computer apart; Windows 11 on ARM runs x86-64 programs
    $machine = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    if ($machine -notin 'AMD64', 'ARM64') {
        throw "pdfblood was not installed: there is no pdfblood for Windows on $machine"
    }

    $folder = if ($env:PDFBLOOD_INSTALL_DIR) { $env:PDFBLOOD_INSTALL_DIR } else { Join-Path $env:LOCALAPPDATA 'Programs\pdfblood' }
    $folder = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($folder)
    $target = Join-Path $folder 'pdfblood.exe'
    $new = Join-Path $folder "pdfblood-new-$PID.exe"
    $work = Join-Path ([IO.Path]::GetTempPath()) "pdfblood-$([Guid]::NewGuid())"
    # the folders that have to be made, the outermost last
    $made = @()
    $at = $folder
    while ($at -and -not (Test-Path -LiteralPath $at)) {
        $made += $at
        $at = Split-Path -Parent $at
    }
    $done = $false
    try {
        $null = New-Item -ItemType Directory -Path $work
        $archive = 'pdfblood-windows-x64.zip'
        $sums = Join-Path $work 'SHA256SUMS'
        $zip = Join-Path $work $archive
        try { Invoke-WebRequest -UseBasicParsing -Uri "$from/SHA256SUMS" -OutFile $sums }
        catch { throw "cannot download $from/SHA256SUMS ($($_.Exception.Message)). Is there a version ${Version}? See $releases" }
        $line = Get-Content -LiteralPath $sums | Where-Object { $_ -match "^[0-9a-f]{64}  $([regex]::Escape($archive))$" } | Select-Object -First 1
        if (-not $line) { throw "this release has no $archive" }
        try { Invoke-WebRequest -UseBasicParsing -Uri "$from/$archive" -OutFile $zip }
        catch { throw "cannot download $from/$archive ($($_.Exception.Message))" }
        $want = $line.Substring(0, 64)
        $have = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($want -ne $have) {
            throw "the checksum of $archive is wrong. It should be $want and is $have. The download broke off, or the file is not the one that was published. Try again"
        }
        # not Expand-Archive: it draws a progress bar whatever is asked of it, and fails where there is no console to draw on
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($zip, $work)

        $old = if (Test-Path -LiteralPath $target) { try { & $target --version } catch { '' } } else { '' }
        $null = New-Item -ItemType Directory -Force -Path $folder
        # beside the old one, so that putting it in its place is one step
        Copy-Item -LiteralPath (Join-Path $work 'pdfblood-windows-x64\pdfblood.exe') -Destination $new
        $now = try { & $new --version } catch { throw "the program does not run on this computer ($($_.Exception.Message))" }
        if ($LASTEXITCODE -ne 0 -or -not $now) { throw 'the program does not run on this computer' }
        if ($Version -ne 'latest' -and $now -ne "pdfblood $Version") { throw "the archive of version $Version holds $now" }
        try { Move-Item -LiteralPath $new -Destination $target -Force }
        catch { throw "cannot write $target. If a pdfblood is running, wait until it ends and try again" }
        $done = $true
    } catch {
        throw "pdfblood was not installed: $($_.Exception.Message)"
    } finally {
        Remove-Item -LiteralPath $new -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
        if (-not $done) {
            foreach ($one in $made) {
                if ((Test-Path -LiteralPath $one) -and -not (Get-ChildItem -LiteralPath $one -Force)) { Remove-Item -LiteralPath $one -Force }
            }
        }
    }

    if (-not $old) { "$now is installed: $target" }
    elseif ($old -eq $now) { "$now was installed already, and is again: $target" }
    else { "$now is installed in place of $($old -replace '^pdfblood ', ''): $target" }
    # between single quotes, as the lines that are shown have it
    $quoted = $folder.Replace("'", "''")
    $remove = if ($env:PDFBLOOD_INSTALL_DIR) { "Remove-Item '$($target.Replace("'", "''"))'" } else { "Remove-Item -Recurse '$quoted'" }
    # The PATH of the user as it is written, with %NAMES% that stay names. [Environment] would put their values in.
    $key = $null
    $own = $null
    try {
        $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)
        $own = [string] $key.GetValue('Path', '', 'DoNotExpandEnvironmentNames')
    } catch { $key = $null }
    $holds = { param($path, $by) @($path -split $by | ForEach-Object { [Environment]::ExpandEnvironmentVariables($_).TrimEnd('\', '/') }) -contains $folder.TrimEnd('\', '/') }
    $here = & $holds $env:Path ([regex]::Escape([IO.Path]::PathSeparator))
    $kept = $key -and (& $holds $own ';')
    $added = $false
    if (-not $here -and -not $kept -and -not $NoPath -and $key -and -not $folder.Contains(';')) {
        try {
            $kind = if ($own) { $key.GetValueKind('Path') } else { 'ExpandString' }
            $key.SetValue('Path', $(if ($own) { "$($own.TrimEnd(';'));$folder" } else { $folder }), $kind)
            $added = $kept = $true
            # Windows tells the desktop of a change only when it makes it itself, so it makes one and takes it back
            $name = "pdfblood-$([Guid]::NewGuid())"
            [Environment]::SetEnvironmentVariable($name, '1', 'User')
            [Environment]::SetEnvironmentVariable($name, [NullString]::Value, 'User')
        } catch { }
    }
    if ($key) { $key.Dispose() }
    if ($kept -and -not $here -and -not $NoPath) { $env:Path = "$($env:Path.TrimEnd([IO.Path]::PathSeparator))$([IO.Path]::PathSeparator)$folder"; $here = $true }
    if ($added) { "$folder is in your PATH now: ``pdfblood`` works in this window and in new ones" }
    if ($here) {
        $first = Get-Command pdfblood -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($first -and $first.Source -ne $target) { "But ``pdfblood`` still runs $($first.Source), which comes first in your PATH" }
    } elseif (-not $kept) {
        "$folder is not in your PATH. This adds it for you alone, and new terminals have it:"
        "  [Environment]::SetEnvironmentVariable('Path', [Environment]::GetEnvironmentVariable('Path', 'User') + ';$quoted', 'User')"
    }
    if ($kept) { $remove += "; `$k = Get-Item HKCU:\Environment; Set-ItemProperty HKCU:\Environment Path (`$k.GetValue('Path', '', 'DoNotExpandEnvironmentNames').Split(';').Where({ `$_ -ne '$quoted' }) -join ';') -Type ExpandString" }
    "To remove it: $remove"
}

Install-Pdfblood $Version ($NoPath -or [bool] $env:PDFBLOOD_NO_PATH)
