# My standing requirements (EXAMPLE - edit me, this copy stays on your PC)
Every project reads this file before working. Replace the examples with your own rules.

## Project layout
- Each tool gets its own folder inside the tools folder. Nothing scattered elsewhere.
- Root: START_<Tool>.bat (double-click starts it), requirements.txt, README.md, main.py.
- Folders: core/ (logic), ui/ (GUI), logs/, docs/, tests/, data/.
- When upgrading: do NOT create new .md files. Append to docs/UPDATES.md under a heading like "v1.1 date", in short paragraphs.

## Behaviour
- Run and test the code yourself before saying it is finished.
- Show real, timestamped progress; log everything at DEBUG level; never hide errors.
- The window must never close immediately on a crash (the .bat ends with pause).
- Prefer installing and caching inside the tool's own folder.

## GUI
- Dark theme, tooltips on anything unclear, right-click paste works, keyboard shortcuts, scrollable pages, settings gear top-right.

## Final reply
- Suggest improvements and ask for the newest log file to check for bugs.
