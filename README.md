# AgentHub

One chat window that builds and maintains software projects for you, and keeps working when one AI account runs out of free messages.

You describe a tool. AgentHub creates its folder, writes the files, runs commands (CMD or PowerShell), tests, and fixes errors in a loop. Every tool is a **project** in the sidebar, like chat history: open it later, describe a problem, and it edits the real files again.

When one AI account hits its limit, the same conversation continues on the next account you added. If every account is out, **Auto-run** waits for the reset and carries on by itself.

## Install on any Windows PC (one line)

Open **Windows PowerShell 5.1** (no admin needed) and paste:

```powershell
irm https://raw.githubusercontent.com/merajahmad1150/AgentHub/main/install.ps1 | iex
```

It asks where to install first, scans the PC, shows what is present and what is missing, and only then installs. Python, packages, caches and temp files all stay inside the folder you choose. Running the same line again updates AgentHub and never touches your accounts, projects or settings.

Dry run (changes nothing): `$env:AGENTHUB_DRYRUN = 1` before the command.

### Manual setup
1. `git clone https://github.com/merajahmad1150/AgentHub.git` (or download the zip) into a folder without special characters.
2. Double-click `setup.bat`.
3. Double-click `START_AgentHub.bat`.

## First use
1. Settings (gear) > Accounts > pick a provider > **Sign in & get key** (opens the provider page; create a key there) > paste it > **List models** > click a model > **Save accounts** > **Test**.
2. Add more accounts in priority order. When one hits its limit the next takes over.
3. **New project**, describe the tool, press Enter.

Use official API keys you are entitled to, and respect each provider's terms. AgentHub fails over between providers and models; it does not create or farm accounts.

## Hardware expectations
Runs fine on a low-spec, CPU-only PC (tested design target: 4-core laptop CPU, 12 GB RAM, no dedicated GPU). AgentHub itself is a small web app; all AI work happens on the providers' servers, so no model weights are downloaded or stored. Projects you ask it to build may have their own needs.

## Folder structure
| Path | What it is |
|---|---|
| `START_AgentHub.bat`, `setup.bat` | start / first-time setup (root) |
| `install.ps1` | the one-line installer |
| `PUBLISH-TO-GITHUB.bat`, `push-changes.bat` | publish / push changes (for the author) |
| `main.py` | entry point |
| `core/` | router (account failover), agent loop, sandboxed tools, project store, config, logging |
| `ui/` | web server, startup window, `templates/`, `static/` (JS, CSS, logo) |
| `defaults/knowledge/` | neutral example notes copied to `data/knowledge/` on first run |
| `data/` | YOUR settings, accounts, projects, notes (git-ignored, never published) |
| `logs/` | one log file per run (git-ignored) |
| `tools/` | preflight, secret checker, publish/push scripts, script linter |
| `docs/` | `UPDATES.md` (changelog), `PUBLISH_GUIDE.md` |
| `tests/` | offline self-test (`python tests\selftest.py`) |

## Privacy
- Your chat messages, and the content of project files the agent reads, are sent to the AI providers **you** configure, and to no one else. Check each provider's data policy.
- API keys are stored only in `data/providers.json` on your PC, masked in the GUI and redacted from logs. They are never committed (the repo ignores `data/`, and a secret scanner blocks commits).
- Phone/LAN mode is protected by a private key in the address; use it only on a trusted network.
- The agent works only inside the project folder and blocks obviously destructive commands. It can still make mistakes: review important output.

## Known limitations
- Free-tier limits and model names change. Model ids are editable and **List models** shows what your key can use.
- Daily quota reset times are estimated; **Clear cooldowns** retries immediately.
- Windows is the target. The `.bat`/`.ps1` scripts have been checked by a linter and walk-throughs, not by an automated Windows run.
- The agent speaks to providers through a text protocol (not native tool calling) so a job can move between providers mid-task.

## License
MIT, see `LICENSE`.
