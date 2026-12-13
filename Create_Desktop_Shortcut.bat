@echo off
cd /d "%~dp0"
echo [%time%] Creating desktop shortcut with the AgentHub logo...
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\AgentHub.lnk'); $s.TargetPath='%~dp0START_AgentHub.bat'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%~dp0ui\static\logo.ico'; $s.Description='AgentHub'; $s.Save()"
if errorlevel 1 (echo [%time%] FAILED to create the shortcut.) else (echo [%time%] Done: AgentHub shortcut is on your Desktop.)
pause
