# tools\push.ps1 - one click: scan -> add -> scan staged -> commit -> pull --rebase -> push.
# Usage:  push-changes.bat            (automatic message)    push-changes.bat "my message"
param([string]$Message = '')


. (Join-Path $PSScriptRoot 'common.ps1')

Set-LogFile (Join-Path $script:Root 'logs') 'push'
$total = 6
$exitCode = 0
try {
    Say ('AgentHub v' + (Get-AppVersion) + ' - push changes to ' + $script:REPO_URL) 'White'

    Step 1 $total 'Check git and the repository'
    Test-FailPoint 1
    Test-GitReady
    if (-not (Test-Path -LiteralPath (Join-Path $script:Root '.git'))) { Stop-Script 'This folder is not a git repository yet.' 'Run PUBLISH-TO-GITHUB.bat first (one time only).' }
    if ((Invoke-Native 'git' @('remote', 'get-url', 'origin') -Quiet).Code -ne 0) { Stop-Script 'No GitHub remote (origin) is set.' 'Run PUBLISH-TO-GITHUB.bat first.' }
    Install-Hook

    Step 2 $total 'Scan what would be uploaded'
    Test-FailPoint 2
    Invoke-SecretCheck

    Step 3 $total 'Stage all changes and scan the staged files'
    Test-FailPoint 3
    [void](Invoke-Native 'git' @('add', '-A') -Quiet)
    Invoke-SecretCheck -Staged
    $changed = @((Invoke-Native 'git' @('diff', '--cached', '--name-only') -Quiet).Lines)
    Say ('changed files: ' + $changed.Count) 'Green'
    foreach ($f in ($changed | Select-Object -First 20)) { Say ('   ' + $f) 'DarkGray' }

    Step 4 $total 'Commit'
    Test-FailPoint 4
    if ($changed.Count -eq 0) { Say 'Nothing changed since the last upload. That is normal.' 'Green' }
    else {
        if (-not $Message) { $Message = 'AgentHub v' + (Get-AppVersion) + ' update ' + (Get-Date -Format 'yyyy-MM-dd HH:mm') }
        $r = Invoke-Native 'git' @('commit', '-m', $Message)
        if ($r.Code -ne 0) { Stop-Script 'git commit failed.' 'If the hook blocked it, fix the files it listed. Otherwise paste the error report into the chat.' }
    }

    Step 5 $total 'Get the newest version from GitHub first (pull --rebase)'
    Test-FailPoint 5
    $r = Invoke-Long 'git pull --rebase' 'git' 'pull --rebase origin main' $script:Root
    if ($r.Code -ne 0) {
        Stop-Script 'git pull --rebase stopped (probably a conflict, or GitHub has changes that clash with yours).' 'Run  git rebase --abort  in this folder to go back to how it was, then paste the error report into the chat. Nothing was uploaded.'
    }

    Step 6 $total 'Upload (push)'
    Test-FailPoint 6
    $r = Invoke-Long 'git push' 'git' 'push origin main' $script:Root
    if ($r.Code -ne 0) {
        $txt = $r.Lines -join ' '
        if ($txt -match 'rejected|non-fast-forward') { Stop-Script 'GitHub rejected the push.' 'Run:  git pull --rebase origin main   then  git push origin main' }
        if ($txt -match 'Authentication|could not read Username|403|denied') { Stop-Script 'GitHub refused the sign-in.' 'Run:  git config --global credential.helper manager   then run push-changes.bat again and sign in as merajahmad1150.' }
        Stop-Script ('git push failed (exit code ' + $r.Code + ').') 'Read the lines above. If unclear, paste the error report into the chat.'
    }
    Write-Host ''
    Say 'DONE. Your changes are on GitHub:' 'Green'
    Say ('   ' + $script:REPO_URL) 'Green'
    Say 'Other PCs get them by running the install command again (it updates in place).' 'Green'
}
catch {
    if ($_.Exception.Message -ne 'HANDLED') {
        Show-Failure $_.Exception.Message 'See the message above. Your files are safe: run push-changes.bat again after fixing it.'
    }
    $exitCode = 1
}
finally {
    Write-Host ''
    [void](Read-Host 'Press Enter to close this window')
}
exit $exitCode
