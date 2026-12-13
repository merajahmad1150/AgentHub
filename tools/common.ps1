# tools\common.ps1 - shared helpers for publish.ps1 / push.ps1 (dot-sourced). Windows PowerShell 5.1.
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

# ---- repository constants (checked for consistency across all files before delivery)
$script:GH_USER = 'merajahmad1150'
$script:REPO = 'AgentHub'
$script:REPO_URL = 'https://github.com/merajahmad1150/AgentHub'
$script:INSTALL_URL = 'https://raw.githubusercontent.com/merajahmad1150/AgentHub/main/install.ps1'
$script:Root = Split-Path -Parent $PSScriptRoot
if ($script:Root -match '[&\^%!\(\)]') {
    Write-Host ('The folder path contains one of & ^ % ! ( ) : ' + $script:Root) -ForegroundColor Red
    Write-Host 'Batch files break on these characters. Move AgentHub to a simple path like D:\Tools\AgentHub and run again.' -ForegroundColor Red
    [void](Read-Host 'Press Enter to close')
    exit 1
}
Set-Location -LiteralPath $script:Root

function Get-AppVersion {
    $f = Join-Path $script:Root 'core\version.py'
    if (Test-Path -LiteralPath $f) {
        $m = [regex]::Match((Get-Content -LiteralPath $f -Raw), 'VERSION\s*=\s*"([^"]+)"')
        if ($m.Success) { return $m.Groups[1].Value }
    }
    return '?'
}

function Invoke-SecretCheck {
    param([switch]$Staged, [switch]$History)
    $py = Find-Python
    if (-not $py) { Stop-Script 'Python was not found, so the secret check cannot run.' 'Run START_AgentHub.bat once (it installs Python through uv), or install Python 3.12 from python.org, then run this again.' }
    $a = @() + $py.Pre + @((Join-Path $script:Root 'tools\check_secrets.py'), '--root', $script:Root)
    if ($Staged) { $a += '--staged' }
    if ($History) { $a += '--history' }
    $r = Invoke-Native $py.Exe $a
    $txt = ($r.Lines -join "`n")
    if ($txt -match 'RESULT: BLOCKED') {
        Stop-Script 'The secret check BLOCKED the upload (details above).' 'Fix the listed files (remove keys / private files / private words), or add the private file to .gitignore. Nothing was uploaded.'
    }
    if ($txt -notmatch 'RESULT: PASSED') {
        Stop-Script ('The secret check did not run properly (exit code ' + $r.Code + ', no result line). This is a Python problem, NOT a blocked file.') 'Run START_AgentHub.bat once so it rebuilds the Python environment, then run this again. If it repeats, paste the error report into the chat.'
    }
}

function Install-Hook {
    $hookDir = Join-Path $script:Root '.git\hooks'
    if (-not (Test-Path -LiteralPath $hookDir)) { New-Item -ItemType Directory -Path $hookDir -Force | Out-Null }
    $lines = @(
        '#!/bin/sh',
        '# AgentHub: blocks commits that contain secrets, private files, media or model files.',
        'PY=""',
        'for c in ".venv/Scripts/python.exe" python python3 "py -3"; do',
        '  if $c --version >/dev/null 2>&1; then PY="$c"; break; fi',
        'done',
        'if [ -z "$PY" ]; then echo "AgentHub hook: no working Python found, refusing to commit unchecked files."; exit 1; fi',
        '$PY tools/check_secrets.py --staged || { echo "AgentHub hook: COMMIT BLOCKED."; exit 1; }'
    )
    $text = ($lines -join "`n") + "`n"
    [IO.File]::WriteAllText((Join-Path $hookDir 'pre-commit'), $text, (New-Object System.Text.ASCIIEncoding))
    Say 'pre-commit hook installed (every commit is scanned automatically, even plain "git commit").' 'Green'
}

function Test-GitReady {
    $g = Get-Command git -ErrorAction SilentlyContinue
    if (-not $g) { Stop-Script 'Git is not installed or not on PATH.' 'Install Git for Windows from https://git-scm.com/download/win (keep the defaults), then open a NEW window and run this again.' }
    Say ('git found: ' + (Get-ToolVersion 'git')) 'Green'
}
