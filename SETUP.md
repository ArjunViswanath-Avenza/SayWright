# Setting up Saywright on your machine

Windows 10 or 11. About 15 minutes, most of it downloads.

## 1. Install the prerequisites

| Tool | Needed? | Get it |
| --- | --- | --- |
| Python 3.12 or newer | Yes | python.org. Tick **Add python.exe to PATH** in the installer. |
| Node.js 20 or newer (LTS) | Yes | nodejs.org |
| Git | Yes | git-scm.com |
| Google Chrome | Recommended | Used for quality checks and to open React exports. Edge works if Chrome is missing. |
| Ollama with `qwen3:8b` | Optional | ollama.com, then `ollama pull qwen3:8b` (about 5 GB). Without it, only commands the rules understand work. |
| Temenos Visualizer | Optional | Only to open saved forms in Visualizer itself. |

## 2. Get the code

```powershell
git clone https://github.com/ArjunViswanath-Avenza/SayWright.git
cd SayWright
```

Ask the repo owner for access if the clone is refused.

## 3. Run setup

```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1
```

It installs the Python and Node packages, creates your own Visualizer project at `workspace\AvenzaBank` from `starter\AvenzaBank`, and checks Chrome, Ollama and Visualizer. Every line should say **OK** or **NOTE**. Fix anything marked **FIX**, then run it again; it skips what's already done. `setup.ps1 -CheckOnly` checks without installing anything.

## 4. Start it

Double-click **`Saywright.cmd`** for the desktop app, or **`Saywright-Chrome.cmd`** to open it in a Chrome window. Then type or say a command, for example `add a heading saying Open an account`.

The first time you use the microphone, the speech model (about 150 MB) downloads once.

## 5. Use your own projects (optional)

- **Your Visualizer workspace:** click the workspace name at the top left, then **+ Add workspace**, and pick the folder Visualizer opens (the folder that contains your project folders). Saywright only writes into forms it created; it never overwrites a project's own forms.
- **Figma import:** the first Figma link you load asks for a Figma personal access token (Figma > Settings > Security > Personal access tokens, read-only file content). It's kept only on your machine, in `%USERPROFILE%\.saywright\figma_token.txt`. Use your own token, never someone else's.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| "not a complete Visualizer project" when starting | Run `setup.ps1` again. It recreates `workspace\AvenzaBank`. |
| "Saywright cannot find viz2react" (or another package) | The clone is incomplete: check that the `lib\` folder exists, then clone again. |
| The canvas stays blank | Run `setup.ps1 -CheckOnly` and fix any **FIX** lines (usually Node packages). |
| Port 8770 already in use | Another Saywright is running. Close it, or set `SAYWRIGHT_PORT` to another port before starting. |

## For maintainers

- Saywright runs on three companion projects (`visualizer-voice`, `visualizer-copilot`, `viz2react`). On the maintainer's machine they sit beside this folder and are used directly. Everyone else runs the copies in `lib\`. After changing any of them, run `python tools/bundle_deps.py` before committing (`--check` reports what differs).
- `starter\AvenzaBank` is a snapshot of the default project. Refresh it with `python tools/bundle_deps.py --starter`.
- Never commit `work\`, `workspace\`, `exports\`, per-user files in `data\` (the `.gitignore` covers them), or a Figma token.
