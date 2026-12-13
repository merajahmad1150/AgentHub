# AgentHub installer (self-contained so it works with:  irm <raw url> | iex ).  Windows PowerShell 5.1.
# ---------------------------------------------------------------------------
# Shared helpers (Windows PowerShell 5.1, ASCII only). Generated into install.ps1 and common.ps1.
# ---------------------------------------------------------------------------
$ErrorActionPreference = 'Stop'
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }
$script:CurStep = 'start'
$script:LogFile = $null
$script:Buffer = New-Object System.Collections.ArrayList
$script:LastOut = Get-Date
$script:Root = $null

function Set-LogFile {
    param([string]$Dir, [string]$Prefix)
    if (-not (Test-Path -LiteralPath $Dir)) { New-Item -ItemType Directory -Path $Dir -Force | Out-Null }
    $script:LogFile = Join-Path $Dir ($Prefix + '_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '.log')
    foreach ($b in $script:Buffer) { Add-Content -LiteralPath $script:LogFile -Value $b }
    $script:Buffer.Clear()
}

function Hide-Secrets {
    param([string]$Text)
    $pats = @('AIza[0-9A-Za-z_\-]{35}', 'AQ\.[A-Za-z0-9_\-]{20,}', 'sk-[A-Za-z0-9_\-]{20,}', 'ghp_[A-Za-z0-9]{36}',
              'github_pat_[A-Za-z0-9_]{22,}', 'hf_[A-Za-z0-9]{30,}', 'xox[baprs]-[A-Za-z0-9\-]{10,}', 'AKIA[0-9A-Z]{16}')
    foreach ($p in $pats) {
        $Text = [regex]::Replace($Text, $p, { param($m) $m.Value.Substring(0, 4) + '***' })
    }
    return $Text
}

function Say {
    param([string]$Msg, [string]$Color = 'Gray')
    $line = '[' + (Get-Date -Format 'HH:mm:ss') + '] ' + $Msg
    Write-Host $line -ForegroundColor $Color
    $script:LastOut = Get-Date
    $safe = Hide-Secrets $line
    if ($script:LogFile) { Add-Content -LiteralPath $script:LogFile -Value $safe } else { [void]$script:Buffer.Add($safe) }
}

function Step {
    param([int]$N, [int]$Total, [string]$Name)
    $script:CurStep = 'STEP ' + $N + '/' + $Total + ' ' + $Name
    Write-Host ''
    Say ('STEP ' + $N + '/' + $Total + '  ' + $Name) 'Cyan'
}

function Test-FailPoint {
    param([int]$N)
    if ($env:AGENTHUB_FAIL_STEP -eq ('' + $N)) { throw ('Simulated failure at step ' + $N + ' (AGENTHUB_FAIL_STEP is set)') }
}

function Get-ToolVersion {
    param([string]$Exe, [string]$Arg = '--version')
    $c = Get-Command $Exe -ErrorAction SilentlyContinue
    if (-not $c) { return 'not found' }
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { $o = & $c.Source $Arg 2>&1 | Select-Object -First 1; return ('' + $o) }
    catch { return 'error reading version' }
    finally { $ErrorActionPreference = $old }
}

function New-ErrorReport {
    param([string]$Step, [string]$What)
    $r = New-Object System.Collections.ArrayList
    [void]$r.Add('ERROR REPORT - AgentHub')
    [void]$r.Add('time: ' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'))
    [void]$r.Add('step: ' + $Step)
    [void]$r.Add('message: ' + $What)
    [void]$r.Add('')
    [void]$r.Add('last 60 log lines:')
    if ($script:LogFile -and (Test-Path -LiteralPath $script:LogFile)) {
        foreach ($l in (Get-Content -LiteralPath $script:LogFile -Tail 60)) { [void]$r.Add('  ' + $l) }
    } else {
        foreach ($l in ($script:Buffer | Select-Object -Last 60)) { [void]$r.Add('  ' + $l) }
    }
    [void]$r.Add('')
    $os = ''
    try { $os = (Get-CimInstance Win32_OperatingSystem).Caption } catch { $os = 'unknown' }
    [void]$r.Add('windows: ' + $os)
    [void]$r.Add('powershell: ' + $PSVersionTable.PSVersion.ToString())
    [void]$r.Add('git: ' + (Get-ToolVersion 'git'))
    [void]$r.Add('uv: ' + (Get-ToolVersion 'uv'))
    [void]$r.Add('python: ' + (Get-ToolVersion 'python'))
    [void]$r.Add('ffmpeg: ' + (Get-ToolVersion 'ffmpeg' '-version'))
    try {
        $drv = if ($script:Root) { [IO.Path]::GetPathRoot($script:Root) } else { [IO.Path]::GetPathRoot($env:TEMP) }
        $di = New-Object System.IO.DriveInfo($drv)
        [void]$r.Add('free disk on ' + $drv + ': ' + [math]::Round($di.AvailableFreeSpace / 1GB, 1) + ' GB')
    } catch { [void]$r.Add('free disk: unknown') }
    return (Hide-Secrets ($r -join "`r`n"))
}

function Show-Failure {
    param([string]$What, [string]$Fix)
    Write-Host ''
    Write-Host ('#' * 72) -ForegroundColor Red
    Write-Host ('  FAILED AT   : ' + $script:CurStep) -ForegroundColor Red
    Write-Host ('  WHAT HAPPENED: ' + $What) -ForegroundColor Red
    Write-Host ('  LIKELY FIX  : ' + $Fix) -ForegroundColor Yellow
    Write-Host ('#' * 72) -ForegroundColor Red
    $rep = New-ErrorReport $script:CurStep $What
    $dir = if ($script:Root) { Join-Path $script:Root 'logs' } else { $env:TEMP }
    try {
        if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
        $file = Join-Path $dir ('error-report_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '.txt')
        Set-Content -LiteralPath $file -Value $rep -Encoding UTF8
        Say ('ERROR REPORT saved: ' + $file) 'Yellow'
    } catch { Say 'Could not save the error report file.' 'Yellow' }
    try {
        Set-Clipboard -Value $rep
        Say 'The ERROR REPORT is copied to your clipboard: paste it into the chat (Ctrl+V).' 'Yellow'
    } catch { Say 'Could not copy to the clipboard: open the report file above and paste its text into the chat.' 'Yellow' }
}

function Stop-Script {
    param([string]$What, [string]$Fix)
    Show-Failure $What $Fix
    throw 'HANDLED'
}

function Invoke-Native {
    param([string]$Exe, [string[]]$Arguments, [switch]$Quiet)
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $code = 1
    $out = $null
    try {
        $out = & $Exe @Arguments 2>&1
        $code = $LASTEXITCODE
    } finally { $ErrorActionPreference = $old }
    $lines = New-Object System.Collections.ArrayList
    foreach ($o in @($out)) {
        if ($null -eq $o) { continue }
        $t = ('' + $o).TrimEnd()
        if ($t.Length -eq 0) { continue }
        if ($t -eq 'System.Management.Automation.RemoteException') { continue }
        [void]$lines.Add($t)
        if (-not $Quiet) { Say ('   ' + $t) 'DarkGray' }
    }
    return [pscustomobject]@{ Code = $code; Lines = @($lines) }
}

function Get-NewLines {
    param([string]$Path, [hashtable]$State, [string]$Key)
    $res = @()
    if (-not (Test-Path -LiteralPath $Path)) { return ,$res }
    $fs = $null
    try {
        $fs = New-Object System.IO.FileStream($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
        [void]$fs.Seek([long]$State[$Key], [IO.SeekOrigin]::Begin)
        $sr = New-Object System.IO.StreamReader($fs)
        $txt = $sr.ReadToEnd()
        $State[$Key] = $fs.Position
        if ($txt.Length -gt 0) { $res = @($txt -split "`r?`n" | Where-Object { $_.Trim().Length -gt 0 }) }
    } catch { $res = @() } finally { if ($fs) { $fs.Dispose() } }
    return ,$res
}

# Runs a long program with LIVE output, a "still working" line every 20 s and a STUCK? warning after 3 minutes of silence.
function Invoke-Long {
    param([string]$Title, [string]$Exe, [string]$ArgLine, [string]$WorkDir, [int]$StuckSeconds = 180)
    $tmp = Join-Path $env:TEMP ('agenthub_' + [guid]::NewGuid().ToString('N'))
    $fo = $tmp + '.out'
    $fe = $tmp + '.err'
    if (-not $WorkDir) { $WorkDir = (Get-Location).Path }
    Say ('RUN: ' + $Exe + ' ' + $ArgLine) 'DarkGray'
    $p = Start-Process -FilePath $Exe -ArgumentList $ArgLine -WorkingDirectory $WorkDir -NoNewWindow -PassThru -RedirectStandardOutput $fo -RedirectStandardError $fe
    $null = $p.Handle
    $state = @{ o = [long]0; e = [long]0 }
    $start = Get-Date
    $lastNew = Get-Date
    $lastBeat = Get-Date
    $warned = $false
    $all = New-Object System.Collections.ArrayList
    while (-not $p.HasExited) {
        Start-Sleep -Milliseconds 600
        $fresh = @()
        $fresh += Get-NewLines $fo $state 'o'
        $fresh += Get-NewLines $fe $state 'e'
        foreach ($l in $fresh) { Say ('   ' + $l) 'DarkGray'; [void]$all.Add($l) }
        $now = Get-Date
        if ($fresh.Count -gt 0) { $lastNew = $now; $lastBeat = $now; $warned = $false }
        if (($now - $lastBeat).TotalSeconds -ge 20) {
            Say ('   ...still working: ' + $Title + ' (' + [int]($now - $start).TotalSeconds + 's)') 'Yellow'
            $lastBeat = $now
        }
        if ((($now - $lastNew).TotalSeconds -ge $StuckSeconds) -and (-not $warned)) {
            $warned = $true
            Say ('STUCK? "' + $Title + '" printed nothing for ' + $StuckSeconds + ' seconds.') 'Red'
            Say '   Likely causes: slow or dropped internet, antivirus/firewall blocking the download, a very large file, or a sign-in window hidden behind other windows.' 'Red'
            Say '   Wait a little longer. If it is still stuck, close this window and paste the newest file from the logs folder into the chat.' 'Red'
        }
    }
    $p.WaitForExit()
    $fresh = @()
    $fresh += Get-NewLines $fo $state 'o'
    $fresh += Get-NewLines $fe $state 'e'
    foreach ($l in $fresh) { Say ('   ' + $l) 'DarkGray'; [void]$all.Add($l) }
    $code = $p.ExitCode
    Remove-Item -LiteralPath $fo, $fe -Force -ErrorAction SilentlyContinue
    Say ('   finished in ' + [int]((Get-Date) - $start).TotalSeconds + 's, exit code ' + $code) 'DarkGray'
    return [pscustomobject]@{ Code = $code; Lines = @($all) }
}

function Test-PythonWorks {
    param([string]$Exe, [string[]]$Pre)
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $o = & $Exe @Pre --version 2>&1
        return (($LASTEXITCODE -eq 0) -and (('' + ($o -join ' ')) -match '^Python 3\.'))
    } catch { return $false } finally { $ErrorActionPreference = $old }
}

function Find-Python {
    $cands = @()
    $v = Join-Path $script:Root '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $v) { $cands += ,@{ Exe = $v; Pre = @(); Name = 'the AgentHub .venv' } }
    $c = Get-Command python -ErrorAction SilentlyContinue
    if ($c -and ($c.Source -notlike '*WindowsApps*')) { $cands += ,@{ Exe = $c.Source; Pre = @(); Name = 'python on PATH' } }
    $c = Get-Command py -ErrorAction SilentlyContinue
    if ($c) { $cands += ,@{ Exe = $c.Source; Pre = @('-3'); Name = 'the py launcher' } }
    foreach ($k in $cands) {
        if (Test-PythonWorks $k.Exe $k.Pre) { Say ('Using Python from ' + $k.Name + ': ' + $k.Exe) 'DarkGray'; return $k }
        Say ('Skipping ' + $k.Name + ' (' + $k.Exe + '): it does not start. If this is the .venv, START_AgentHub.bat rebuilds it.') 'Yellow'
    }
    return $null
}

# ===========================================================================
#  AgentHub installer.   Run in Windows PowerShell 5.1:
#     irm https://raw.githubusercontent.com/merajahmad1150/AgentHub/main/install.ps1 | iex
#  Safe to run again: re-running UPDATES the install and never touches your accounts, projects or settings.
#  Optional switches (set before running):  $env:AGENTHUB_DRYRUN = 1   $env:AGENTHUB_DIR = 'D:\Tools\AgentHub'
# ===========================================================================
$script:GH_USER = 'merajahmad1150'
$script:REPO = 'AgentHub'
$script:REPO_URL = 'https://github.com/merajahmad1150/AgentHub'
$script:INSTALL_URL = 'https://raw.githubusercontent.com/merajahmad1150/AgentHub/main/install.ps1'
$script:ZIP_URL = 'https://github.com/merajahmad1150/AgentHub/archive/refs/heads/main.zip'
$script:DryRun = ($env:AGENTHUB_DRYRUN -eq '1')

function Test-InstallDir {
    param([string]$Path)
    $res = @{ Errors = @(); Warnings = @() }
    if (-not [IO.Path]::IsPathRooted($Path)) { $res.Errors += 'Please give a full path such as D:\Tools\AgentHub.'; return $res }
    if ($Path -match '[&\^%!\(\)]') { $res.Errors += 'The path must not contain any of  & ^ % ! ( )  (batch files break on them).'; return $res }
    $q = [IO.Path]::GetPathRoot($Path)
    if (-not (Test-Path -LiteralPath $q)) { $res.Errors += ('Drive ' + $q + ' does not exist on this PC.'); return $res }
    if ($Path -match '^[cC]:') { $res.Warnings += 'This is the C: drive. You asked to keep C: free, so D: or another drive is better.' }
    if ($Path -match '\s') { $res.Warnings += 'The path contains spaces. It usually works, but a path without spaces is safer.' }
    if ($Path -cmatch '[^\x00-\x7F]') { $res.Warnings += 'The path contains non-English characters. Some tools break on these; plain English letters are safer.' }
    return $res
}

function Show-Table {
    param($Rows)
    Write-Host ''
    Write-Host ('  {0,-26} {1,-12} {2}' -f 'ITEM', 'STATUS', 'WHAT HAPPENS') -ForegroundColor White
    Write-Host ('  ' + ('-' * 74)) -ForegroundColor DarkGray
    foreach ($r in $Rows) {
        $c = 'Green'
        if ($r.Status -eq 'MISSING') { $c = 'Yellow' }
        if ($r.Status -eq 'PROBLEM') { $c = 'Red' }
        Write-Host ('  {0,-26} {1,-12} {2}' -f $r.Item, $r.Status, $r.Action) -ForegroundColor $c
    }
    Write-Host ''
}

function Ask-YesNo {
    param([string]$Question, [bool]$Default)
    $hint = if ($Default) { '[Y/n]' } else { '[y/N]' }
    $a = Read-Host ($Question + ' ' + $hint)
    if (-not $a) { return $Default }
    return ($a.Trim().ToLower().StartsWith('y'))
}

$exitCode = 0
$total = 8
try {
    Write-Host ''
    Write-Host '  AgentHub installer' -ForegroundColor Cyan
    Write-Host '  One chat window that builds your tools and keeps going when an AI account hits its limit.' -ForegroundColor DarkGray
    if ($PSVersionTable.PSVersion.Major -ne 5) { Say ('Note: tested on Windows PowerShell 5.1, you are on ' + $PSVersionTable.PSVersion.ToString()) 'Yellow' }
    if ($script:DryRun) { Say 'DRY RUN is ON: nothing will be changed on this PC.' 'Yellow' }

    # ---------------------------------------------------------------- 1. folder
    Step 1 $total 'Choose the install folder'
    Test-FailPoint 1
    $defaultDir = 'D:\Tools\AgentHub'
    if (-not (Test-Path -LiteralPath 'D:\')) { $defaultDir = Join-Path $env:USERPROFILE 'AgentHub'; Say 'There is no D: drive here, so the default is inside your user folder.' 'Yellow' }
    $dir = $env:AGENTHUB_DIR
    while ($true) {
        if (-not $dir) {
            $dir = Read-Host ('Install AgentHub where?  (Enter = ' + $defaultDir + ')')
            if (-not $dir) { $dir = $defaultDir }
        }
        $dir = $dir.Trim().Trim('"').TrimEnd('\')
        $chk = Test-InstallDir $dir
        if ($chk.Errors.Count -gt 0) { foreach ($e in $chk.Errors) { Say $e 'Red' }; $dir = $null; $env:AGENTHUB_DIR = $null; continue }
        foreach ($w in $chk.Warnings) { Say ('Warning: ' + $w) 'Yellow' }
        if ($chk.Warnings.Count -gt 0 -and -not (Ask-YesNo 'Use this folder anyway?' $false)) { $dir = $null; $env:AGENTHUB_DIR = $null; continue }
        break
    }
    $script:Root = $dir
    if ((Test-Path -LiteralPath $dir) -and (@(Get-ChildItem -LiteralPath $dir -Force -ErrorAction SilentlyContinue).Count -gt 0) -and -not (Test-Path -LiteralPath (Join-Path $dir 'main.py'))) {
        Say 'That folder already contains other files that do not look like AgentHub.' 'Yellow'
        if (-not (Ask-YesNo 'Install into it anyway? (your other files are not touched)' $false)) { Stop-Script 'Cancelled: the chosen folder is not empty.' 'Run the command again and choose an empty or new folder.' }
    }
    if (-not $script:DryRun) { Set-LogFile (Join-Path $dir 'logs') 'install' } else { Say 'Dry run: no log file is written.' }
    Say ('Install folder: ' + $dir) 'Green'

    # ---------------------------------------------------------------- 2. scan
    Step 2 $total 'Scan this PC: what is present and what is missing'
    Test-FailPoint 2
    $rows = New-Object System.Collections.ArrayList
    $hasGit = [bool](Get-Command git -ErrorAction SilentlyContinue)
    $uvPath = $null
    $c = Get-Command uv -ErrorAction SilentlyContinue
    if ($c) { $uvPath = $c.Source }
    if (-not $uvPath -and (Test-Path -LiteralPath (Join-Path $dir 'bin\uv'))) {
        $f = Get-ChildItem -LiteralPath (Join-Path $dir 'bin\uv') -Recurse -Filter 'uv.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($f) { $uvPath = $f.FullName }
    }
    $venvOk = Test-Path -LiteralPath (Join-Path $dir '.venv\Scripts\python.exe')
    $drv = [IO.Path]::GetPathRoot($dir)
    $freeGb = 0
    try { $freeGb = [math]::Round((New-Object System.IO.DriveInfo($drv)).AvailableFreeSpace / 1GB, 1) } catch { }
    $net = $false
    try { $r0 = Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com' -Method Head -TimeoutSec 20; $net = ($r0.StatusCode -eq 200) } catch { $net = $false }
    [void]$rows.Add([pscustomobject]@{ Item = 'Windows PowerShell'; Status = 'OK'; Action = ('version ' + $PSVersionTable.PSVersion.ToString()) })
    [void]$rows.Add([pscustomobject]@{ Item = 'Internet (github.com)'; Status = $(if ($net) { 'OK' } else { 'PROBLEM' }); Action = $(if ($net) { 'reachable' } else { 'cannot reach GitHub: check your connection / proxy / antivirus' }) })
    [void]$rows.Add([pscustomobject]@{ Item = ('Free space on ' + $drv); Status = $(if ($freeGb -ge 1.5) { 'OK' } else { 'PROBLEM' }); Action = ($freeGb.ToString() + ' GB free (about 1.5 GB needed)') })
    [void]$rows.Add([pscustomobject]@{ Item = 'git'; Status = $(if ($hasGit) { 'OK' } else { 'MISSING' }); Action = $(if ($hasGit) { 'will clone/update with git' } else { 'not needed: a zip download is used instead' }) })
    [void]$rows.Add([pscustomobject]@{ Item = 'uv (Python manager)'; Status = $(if ($uvPath) { 'OK' } else { 'MISSING' }); Action = $(if ($uvPath) { $uvPath } else { ('will be installed into ' + $dir + '\bin\uv') }) })
    [void]$rows.Add([pscustomobject]@{ Item = 'Python 3.12 + packages'; Status = $(if ($venvOk) { 'OK' } else { 'MISSING' }); Action = $(if ($venvOk) { 'existing .venv found: packages are refreshed' } else { ('uv will install Python and packages into ' + $dir + '\.venv and \python') }) })
    [void]$rows.Add([pscustomobject]@{ Item = 'AI model weights'; Status = 'OK'; Action = 'none needed: AI runs through the API keys you add later' })
    [void]$rows.Add([pscustomobject]@{ Item = 'AgentHub files'; Status = $(if (Test-Path -LiteralPath (Join-Path $dir 'main.py')) { 'OK' } else { 'MISSING' }); Action = $(if (Test-Path -LiteralPath (Join-Path $dir 'main.py')) { 'present: will be UPDATED (your data is kept)' } else { ('will be downloaded into ' + $dir) }) })
    Show-Table $rows
    if (-not $net) { Stop-Script 'No connection to github.com.' 'Check the internet, VPN or proxy, and that your antivirus/firewall allows PowerShell to download.' }
    if ($freeGb -lt 1.5) { Stop-Script ('Only ' + $freeGb + ' GB free on ' + $drv) 'Free some space or choose another drive.' }
    Say 'Everything stays inside the install folder (Python, packages, caches, temp files, logs).' 'Green'
    Say 'Outside it only: the optional desktop shortcut, the Windows Firewall question if you later use phone mode, and your normal git sign-in.' 'DarkGray'

    # ---------------------------------------------------------------- 3. confirm
    Step 3 $total 'Confirm'
    Test-FailPoint 3
    if ($script:DryRun) { Say 'DRY RUN finished: nothing was changed. Run without AGENTHUB_DRYRUN to install for real.' 'Yellow'; return }
    if (-not (Ask-YesNo 'Install / update AgentHub now?' $true)) { Say 'Cancelled by you. Nothing was changed.' 'Yellow'; return }
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }

    # keep EVERYTHING inside the install folder for every tool started from here
    $cache = Join-Path $dir 'cache'
    foreach ($s in @('uv', 'pip', 'tmp', 'hf', 'torch', 'npm')) { New-Item -ItemType Directory -Path (Join-Path $cache $s) -Force | Out-Null }
    $env:UV_CACHE_DIR = Join-Path $cache 'uv'
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $dir 'python'
    $env:PIP_CACHE_DIR = Join-Path $cache 'pip'
    $env:HF_HOME = Join-Path $cache 'hf'
    $env:TORCH_HOME = Join-Path $cache 'torch'
    $env:TMP = Join-Path $cache 'tmp'
    $env:TEMP = Join-Path $cache 'tmp'

    # ---------------------------------------------------------------- 4. download
    Step 4 $total 'Download AgentHub from GitHub'
    Test-FailPoint 4
    $done = $false
    if ($hasGit) {
        if (Test-Path -LiteralPath (Join-Path $dir '.git')) {
            Say 'Existing git install found: updating.' 'Green'
            $r = Invoke-Long 'git pull' 'git' 'pull --ff-only' $dir
            if ($r.Code -eq 0) { $done = $true } else { Say 'git pull did not work (local edits?). Falling back to a zip update.' 'Yellow' }
        } elseif (-not (Test-Path -LiteralPath (Join-Path $dir 'main.py')) -and (@(Get-ChildItem -LiteralPath $dir -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -ne 'cache' -and $_.Name -ne 'logs' }).Count -eq 0)) {
            $tmpClone = Join-Path $cache 'clone_tmp'
            if (Test-Path -LiteralPath $tmpClone) { Remove-Item -LiteralPath $tmpClone -Recurse -Force -ErrorAction SilentlyContinue }
            $r = Invoke-Long 'git clone' 'git' ('clone --depth 1 "' + $script:REPO_URL + '.git" "' + $tmpClone + '"') $cache
            if ($r.Code -eq 0) {
                Get-ChildItem -LiteralPath $tmpClone -Force | ForEach-Object { Move-Item -LiteralPath $_.FullName -Destination $dir -Force }
                Remove-Item -LiteralPath $tmpClone -Recurse -Force -ErrorAction SilentlyContinue
                $done = $true
            } else { Say 'git clone failed. Falling back to a zip download.' 'Yellow' }
        }
    }
    if (-not $done) {
        $zip = Join-Path $cache 'tmp\agenthub_main.zip'
        $ex = Join-Path $cache 'tmp\agenthub_extract'
        Say ('Downloading ' + $script:ZIP_URL) 'White'
        Invoke-WebRequest -UseBasicParsing -Uri $script:ZIP_URL -OutFile $zip
        if (Test-Path -LiteralPath $ex) { Remove-Item -LiteralPath $ex -Recurse -Force }
        Expand-Archive -LiteralPath $zip -DestinationPath $ex -Force
        $inner = Get-ChildItem -LiteralPath $ex | Select-Object -First 1
        Copy-Item -Path (Join-Path $inner.FullName '*') -Destination $dir -Recurse -Force
        Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $ex -Recurse -Force -ErrorAction SilentlyContinue
        $done = $true
        Say 'Files copied (your data folder, accounts and projects were not touched).' 'Green'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $dir 'setup.bat'))) { Stop-Script 'The download finished but setup.bat is missing.' 'Run the command again. If it repeats, the repository may be incomplete: paste the error report into the chat.' }

    # ---------------------------------------------------------------- 5. setup
    Step 5 $total 'Install Python and packages (uv, .venv, requirements)'
    Test-FailPoint 5
    Say 'The first run downloads Python and packages: a few minutes on a slow connection.' 'Yellow'
    $r = Invoke-Long 'setup.bat' 'cmd.exe' ('/c ""' + (Join-Path $dir 'setup.bat') + '" /auto"') $dir
    if ($r.Code -ne 0) { Stop-Script ('setup.bat failed (exit code ' + $r.Code + ').') 'Read the lines above (they name the failing step). Common causes: blocked download (antivirus/firewall), no disk space, or a path with special characters.' }

    # ---------------------------------------------------------------- 6. preflight
    Step 6 $total 'Pre-flight check'
    Test-FailPoint 6
    $py = Join-Path $dir '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $py) {
        $r = Invoke-Long 'preflight' $py ('"' + (Join-Path $dir 'tools\preflight.py') + '"') $dir
        if ($r.Code -ne 0) { Say 'Some required items are missing (see the table). Run setup.bat again after fixing them.' 'Yellow' }
    } else { Stop-Script 'The Python environment was not created.' 'Run setup.bat inside the install folder and read its error.' }

    # ---------------------------------------------------------------- 7. shortcut
    Step 7 $total 'Desktop shortcut (optional)'
    Test-FailPoint 7
    if (Ask-YesNo 'Create an AgentHub shortcut with the logo on your Desktop?' $true) {
        try {
            $sh = New-Object -ComObject WScript.Shell
            $lnk = $sh.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'AgentHub.lnk'))
            $lnk.TargetPath = Join-Path $dir 'START_AgentHub.bat'
            $lnk.WorkingDirectory = $dir
            $lnk.IconLocation = Join-Path $dir 'ui\static\logo.ico'
            $lnk.Save()
            Say 'Shortcut created on the Desktop.' 'Green'
        } catch { Say ('Could not create the shortcut: ' + $_.Exception.Message) 'Yellow' }
    }

    # ---------------------------------------------------------------- 8. summary
    Step 8 $total 'Done'
    Test-FailPoint 8
    Write-Host ''
    Say '================================================================' 'Green'
    Say 'AgentHub is installed.' 'Green'
    Say ('   Program + data : ' + $dir) 'White'
    Say ('   Python + caches: ' + $dir + '\python  and  ' + $dir + '\cache') 'White'
    Say ('   logs           : ' + $dir + '\logs') 'White'
    Say ('   Start it       : ' + $dir + '\START_AgentHub.bat') 'White'
    Say ('   Update later   : run the same install command again, or ' + $dir + '\push-changes.bat if you are the author') 'White'
    Say 'First time: Settings (gear) > Accounts > pick a provider > Sign in & get key > paste key > List models > Save.' 'Yellow'
    Say '================================================================' 'Green'
    if (Ask-YesNo 'Start AgentHub now?' $false) { Start-Process -FilePath (Join-Path $dir 'START_AgentHub.bat') -WorkingDirectory $dir }
}
catch {
    if ($_.Exception.Message -ne 'HANDLED') {
        Show-Failure $_.Exception.Message 'See the message above. It is safe to run the install command again: finished steps are skipped.'
    }
    $exitCode = 1
}
finally {
    $ErrorActionPreference = 'Continue'
    Write-Host ''
    [void](Read-Host 'Press Enter to close this window')
}
