# AgentHub updates

## v1.0 Oct 24, 2026

First release.

Multi-account failover between Gemini, OpenAI-compatible providers (DeepSeek, OpenAI, Groq, OpenRouter, Ollama). Limit detection reads the provider's retry delay and puts that account on cooldown, then the same conversation continues on the next account.

Project sidebar with persistent chat history per tool, adopt-existing-folder support, sandboxed file tools, command runner with live logging, automatic Python syntax and JSON checks after every file write.

Auto-run waits for the earliest limit reset and continues by itself. Startup chooser for this-computer or Wi-Fi mode with a private key and QR code.

## v1.1 Oct 25, 2026

New logo (gradient hub-and-bolt) used in the sidebar, empty screens, settings, favicon and browser tab, the startup chooser window, and a new Create_Desktop_Shortcut.bat that puts an AgentHub icon on your Desktop.

Fixed unreadable text: dropdown lists were light text on a white background. Dropdowns, placeholders and colour emoji now render clearly.

New "List models" button on every account. It asks the provider which models your key can use and lets you click one. The Gemini presets now use the auto-latest names, so a retired model no longer breaks them. Presets were added for Cerebras, Mistral, GitHub Models and NVIDIA, and the "Sign in & get key" button opens the provider page where you log in and create a key.

Fixed from your logs: an empty key now says so clearly instead of a vague 403. A retired model (404) now explains itself and points to List models. A Gemini address entered as OpenAI-compatible is corrected automatically. Saving or editing an account clears its cooldown so it is retried straight away. A broken account is no longer reported as "out of free messages", and auto-run no longer waits 6 hours for it.

## v1.2 Dec 8, 2026

GitHub-ready release. New one-line installer (install.ps1) that asks the install folder first, scans the PC, shows what is present or missing, installs Python and packages inside that folder only, and can be re-run to update. New setup.bat, a pre-flight table (tools\preflight.py) and the version number shown in the window title, the console, the launcher and the GUI.

Publishing tools: PUBLISH-TO-GITHUB.bat for the first upload and push-changes.bat for every later one. Both scan first with a secret checker (API key formats, private files, media and model files, private words from config\denylist.local.txt, key-like values in git history) and install a pre-commit hook so even a plain git commit is checked. Every step is time-stamped, long steps print "still working" and a STUCK warning, and any failure writes an error report to Logs\ and copies it to the clipboard.

Privacy clean-up: default paths are now relative to where AgentHub is installed (no personal drive paths), your notes and rules moved to a git-ignored data\knowledge folder with neutral examples in defaults\knowledge, and examples in the GUI and docs were made generic. The unused colorama dependency was removed; requirements.txt and pyproject.toml now list only what the code imports.

## v1.2.1 Dec 9, 2026

Fixed from your error report: the publish scan picked the Python inside the AgentHub .venv without testing it. That .venv was broken (uv trampoline "failed to spawn Python child process"), and the crash exit code was misread as "BLOCKED". The scripts now only use a Python that actually starts and fall back to the system Python or the py launcher. The secret checker prints an explicit RESULT line (PASSED, BLOCKED or CRASHED) and the scripts decide from that line, so a crash can no longer look like a blocked upload. The commit hook uses the same validated lookup.

START_AgentHub.bat and setup.bat now detect a broken .venv, delete it and rebuild it automatically. The harmless "System.Management.Automation.RemoteException" lines are no longer printed.
