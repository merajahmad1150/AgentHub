# tools\publish.ps1 - FIRST-TIME publish of AgentHub to GitHub. Windows PowerShell 5.1, no admin rights needed.
# Order: init -> scan -> hook -> add+scan staged -> commit -> create repo -> push.
param([switch]$DryRun)


. (Join-Path $PSScriptRoot 'common.ps1')

Set-LogFile (Join-Path $script:Root 'logs') 'publish'
$total = 8
$exitCode = 0
try {
    Say ('AgentHub v' + (Get-AppVersion) + ' - publish to ' + $script:REPO_URL) 'White'
    Say ('Folder: ' + $script:Root + '   Log: ' + $script:LogFile)

    Step 1 $total 'Check that git is installed'
    Test-FailPoint 1
    Test-GitReady

    Step 2 $total 'Create the local git repository (nothing is uploaded yet)'
    Test-FailPoint 2
    if (-not (Test-Path -LiteralPath (Join-Path $script:Root '.git'))) {
        $r = Invoke-Native 'git' @('init')
        if ($r.Code -ne 0) { Stop-Script 'git init failed.' 'Check that the folder is writable and not inside OneDrive / a protected folder.' }
        [void](Invoke-Native 'git' @('symbolic-ref', 'HEAD', 'refs/heads/main') -Quiet)
        Say 'new repository created on branch main.' 'Green'
    } else { Say 'a repository already exists here: reusing it.' 'Green' }
    $n = (Invoke-Native 'git' @('config', 'user.name') -Quiet).Lines -join ''
    $e = (Invoke-Native 'git' @('config', 'user.email') -Quiet).Lines -join ''
    if (-not $n -or -not $e) {
        Say 'git does not know your name/e-mail yet (needed once for commits).' 'Yellow'
        if (-not $n) { $n = Read-Host 'Your name (shown on commits)' }
        if (-not $e) { $e = Read-Host 'Your e-mail (GitHub e-mail or the noreply address from GitHub settings)' }
        [void](Invoke-Native 'git' @('config', 'user.name', $n) -Quiet)
        [void](Invoke-Native 'git' @('config', 'user.email', $e) -Quiet)
        Say 'saved for this repository only.' 'Green'
    }

    Step 3 $total 'Scan exactly what git would upload (keys, private files, personal data)'
    Test-FailPoint 3
    Invoke-SecretCheck -History

    Step 4 $total 'Install the safety hook that scans every future commit'
    Test-FailPoint 4
    Install-Hook

    Step 5 $total 'Stage everything and scan the staged files'
    Test-FailPoint 5
    [void](Invoke-Native 'git' @('add', '-A') -Quiet)
    Invoke-SecretCheck -Staged
    $staged = @((Invoke-Native 'git' @('diff', '--cached', '--name-only') -Quiet).Lines)
    Say ('files that will be uploaded: ' + $staged.Count) 'Green'
    foreach ($f in ($staged | Select-Object -First 15)) { Say ('   ' + $f) 'DarkGray' }
    if ($staged.Count -gt 15) { Say ('   ... and ' + ($staged.Count - 15) + ' more') 'DarkGray' }
    if ($DryRun) { Say 'DRY RUN: stopping here. Nothing was committed or uploaded.' 'Yellow'; return }

    Step 6 $total 'Commit'
    Test-FailPoint 6
    $q = Invoke-Native 'git' @('diff', '--cached', '--quiet') -Quiet
    if ($q.Code -eq 0) { Say 'nothing new to commit (already committed): continuing.' 'Yellow' }
    else {
        $r = Invoke-Native 'git' @('commit', '-m', ('AgentHub v' + (Get-AppVersion) + ' - first release'))
        if ($r.Code -ne 0) { Stop-Script 'git commit failed.' 'If the hook blocked it, fix the files it listed. Otherwise paste the error report into the chat.' }
    }

    Step 7 $total 'Create the GitHub repository'
    Test-FailPoint 7
    $hasRemote = (Invoke-Native 'git' @('remote', 'get-url', 'origin') -Quiet).Code -eq 0
    if ($hasRemote) { Say 'a remote called origin already exists: skipping creation.' 'Green' }
    else {
        $gh = Get-Command gh -ErrorAction SilentlyContinue
        $ghOk = $false
        if ($gh) { $ghOk = (Invoke-Native 'gh' @('auth', 'status') -Quiet).Code -eq 0 }
        if ($ghOk) {
            Say 'GitHub CLI is signed in: creating the public repository automatically.' 'Green'
            $r = Invoke-Native 'gh' @('repo', 'create', ($script:GH_USER + '/' + $script:REPO), '--public', '--description', 'One chat window that builds and maintains your tools and keeps going when an AI account hits its limit.')
            if ($r.Code -ne 0 -and (($r.Lines -join ' ') -notmatch 'already exists')) { Stop-Script 'gh could not create the repository.' 'Create it by hand (see the clicks below) and run this script again.' }
        } else {
            $url = 'https://github.com/new?name=' + $script:REPO + '&visibility=public'
            Say 'Opening GitHub in your browser. Do EXACTLY this:' 'Yellow'
            Say ('   1. Repository name must be:  ' + $script:REPO) 'Yellow'
            Say '   2. Choose Public.' 'Yellow'
            Say '   3. Leave "Add a README", "Add .gitignore" and "Choose a license" all UNCHECKED.' 'Yellow'
            Say '   4. Click the green "Create repository" button.' 'Yellow'
            try { Start-Process $url } catch { Say ('Open this address yourself: ' + $url) 'Yellow' }
            [void](Read-Host 'When the empty repository exists, press Enter here')
        }
        [void](Invoke-Native 'git' @('remote', 'add', 'origin', ($script:REPO_URL + '.git')) -Quiet)
    }
    [void](Invoke-Native 'git' @('remote', 'set-url', 'origin', ($script:REPO_URL + '.git')) -Quiet)

    Step 8 $total 'Upload (push) to GitHub'
    Test-FailPoint 8
    $ls = Invoke-Native 'git' @('ls-remote', '--heads', 'origin') -Quiet
    if ($ls.Code -ne 0) {
        Stop-Script ('Cannot reach ' + $script:REPO_URL + '.git (' + (($ls.Lines | Select-Object -First 2) -join ' ') + ')') 'Check the internet, that the repository really exists with exactly this name, and that you are signed in to GitHub as merajahmad1150 (a sign-in window may be hidden behind other windows).'
    }
    if (@($ls.Lines).Count -gt 0) {
        Stop-Script 'The GitHub repository is NOT empty (a README or licence was probably added when it was created).' 'Easiest: on GitHub open the repo > Settings > scroll down > Delete this repository, create it again EMPTY, run this script again. Or run:  git pull origin main --allow-unrelated-histories --no-edit   then run this script again.'
    }
    Say 'A GitHub sign-in window can appear the first time: sign in as merajahmad1150.' 'Yellow'
    $r = Invoke-Long 'git push' 'git' 'push -u origin main' $script:Root
    if ($r.Code -ne 0) {
        $txt = $r.Lines -join ' '
        if ($txt -match 'rejected|non-fast-forward') { Stop-Script 'GitHub rejected the push (it has commits you do not have).' 'Run these two commands in this folder, then run push-changes.bat:  git pull --rebase origin main   and   git push -u origin main' }
        if ($txt -match 'Authentication|could not read Username|403|denied') { Stop-Script 'GitHub refused the sign-in.' 'Run:  git config --global credential.helper manager   then run this script again and sign in as merajahmad1150 in the window that opens.' }
        Stop-Script ('git push failed (exit code ' + $r.Code + ').') 'Read the lines above. If unclear, paste the error report into the chat.'
    }

    Write-Host ''
    Say '================================================================' 'Green'
    Say 'PUBLISHED.' 'Green'
    Say ('Your repository : ' + $script:REPO_URL) 'Green'
    Say 'Install command for ANY Windows PC (Windows PowerShell 5.1):' 'Green'
    Say ('   irm ' + $script:INSTALL_URL + ' | iex') 'White'
    Say 'Later, to upload changes: double-click push-changes.bat' 'Green'
    Say '================================================================' 'Green'
    try {
        $ok = $false
        foreach ($i in 1..4) {
            try { $resp = Invoke-WebRequest -UseBasicParsing -Uri $script:INSTALL_URL -TimeoutSec 20; if ($resp.StatusCode -eq 200) { $ok = $true; break } } catch { Start-Sleep -Seconds 5 }
        }
        if ($ok) { Say 'Verified: the install script is downloadable from GitHub (HTTP 200).' 'Green' }
        else { Say 'Could not download install.ps1 from GitHub yet (it can take a minute). Try the install command again shortly.' 'Yellow' }
    } catch { Say 'Verification skipped.' 'Yellow' }
    try { Start-Process $script:REPO_URL } catch { }
}
catch {
    if ($_.Exception.Message -ne 'HANDLED') {
        Show-Failure $_.Exception.Message 'See the message above. Nothing is lost: run this script again after fixing it.'
    }
    $exitCode = 1
}
finally {
    Write-Host ''
    [void](Read-Host 'Press Enter to close this window')
}
exit $exitCode
