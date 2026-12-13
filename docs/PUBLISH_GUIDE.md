# Publishing AgentHub to GitHub - beginner guide

You only do the FIRST publish once. After that, one double-click uploads every change.
Everything below is for Windows PowerShell 5.1 (the normal blue PowerShell). Nothing needs admin rights.

## Before you start (once)
1. Git for Windows must be installed (you already use git, so it is).
2. Be signed in to GitHub as `merajahmad1150` in your browser.
3. Put your private words (names, channel, brand, anything personal) one per line into `config\denylist.local.txt`. Create the `config` folder if it does not exist. The file stays on your PC and is never uploaded. The scan blocks any file that contains them.
4. Your API keys live in `data\providers.json`. That whole `data` folder is git-ignored. Do not move keys anywhere else.

## First publish (about 2 minutes)
1. Open the AgentHub folder in Explorer.
2. Double-click **PUBLISH-TO-GITHUB.bat**.
3. Watch the steps (each line has a time stamp):
   1. checks git, 2. creates the local repository, 3. scans exactly what would be uploaded,
   4. installs the safety hook, 5. stages and scans again, 6. commits, 7. creates the GitHub repository, 8. uploads.
4. At step 7 your browser opens GitHub's "Create a new repository" page. Do exactly this:
   - Repository name: `AgentHub` (already filled in)
   - Choose **Public**
   - Leave **Add a README**, **Add .gitignore** and **Choose a license** all **UNCHECKED**
   - Click the green **Create repository** button
   - Come back to the black window and press **Enter**
   (If you have the GitHub CLI `gh` installed and signed in, this step is automatic.)
5. A GitHub sign-in window may appear once at step 8. Sign in as `merajahmad1150`. It can hide behind other windows.
6. When you see **PUBLISHED**, your repository is at https://github.com/merajahmad1150/AgentHub and the script prints the install command and checks that it downloads.

If it stops, a red box tells you WHICH step, WHAT happened and the LIKELY FIX. An ERROR REPORT is saved in `logs\` and copied to your clipboard: paste it into the chat with Ctrl+V.
If it seems stuck, after 3 minutes it prints a **STUCK?** line with the likely causes (slow internet, antivirus, hidden sign-in window).

## The install command for any other PC
```powershell
irm https://raw.githubusercontent.com/merajahmad1150/AgentHub/main/install.ps1 | iex
```
It asks the install folder first, scans the PC, shows what is missing, then installs everything inside that folder.

## Uploading changes later (one click)
Double-click **push-changes.bat**. It scans, stages, scans again, commits (automatic message with version and time), pulls, and pushes. "Nothing changed" is a normal result.
With your own message: `push-changes.bat "fixed the model list"`

Plain-git alternative (3 lines, still protected by the hook):
```
git add -A
git commit -m "my message"
git push
```
If the safety hook blocks the commit, it lists the file and line. Fix it, then repeat.

## After changing the version
Edit `core\version.py` (the single place for the version), add a short paragraph under a new heading in `docs\UPDATES.md`, then run push-changes.bat.

## If a key was ever committed
Revoke that key at the provider and create a new one first. Deleting the file later does not remove it from git history.
