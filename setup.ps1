# Saywright setup for a new machine (Windows). Run from this folder:
#   powershell -ExecutionPolicy Bypass -File setup.ps1            install packages, make the starter project, check tools
#   powershell -ExecutionPolicy Bypass -File setup.ps1 -CheckOnly  only check; install nothing
# Safe to run again: it skips what is already there.
param([switch]$CheckOnly)

$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$problems = 0
function Ok($msg) { Write-Host "  OK    $msg" -ForegroundColor Green }
function Warn($msg) { Write-Host "  NOTE  $msg" -ForegroundColor Yellow }
function Bad($msg) { Write-Host "  FIX   $msg" -ForegroundColor Red; $script:problems++ }
function Step($msg) { Write-Host ""; Write-Host $msg -ForegroundColor Cyan }

Step "1. Python and Node"
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { Bad "Python not found. Install Python 3.12 or newer from python.org (tick 'Add python.exe to PATH'), then run setup again."; exit 1 }
$pyv = (& python -c "import sys; print('%d.%d' % sys.version_info[:2])").Trim()
if ([version]$pyv -lt [version]"3.11") { Bad "Python $pyv is too old: install 3.12 or newer."; exit 1 }
Ok "Python $pyv"
$node = Get-Command node -ErrorAction SilentlyContinue
if (-not $node) { Bad "Node.js not found. Install Node 20 or newer (LTS) from nodejs.org, then run setup again."; exit 1 }
$nodev = (& node --version).Trim().TrimStart("v")
if ([version]$nodev -lt [version]"20.0") { Bad "Node $nodev is too old: install 20 or newer." } else { Ok "Node $nodev" }

# the companion packages: beside this folder where they are developed, else bundled in lib/
$viz2react = Join-Path (Split-Path $here -Parent) "viz2react"
if (-not (Test-Path $viz2react)) { $viz2react = Join-Path $here "lib\viz2react" }
if (-not (Test-Path (Join-Path $viz2react "package.json"))) { Bad "viz2react is missing (expected lib\viz2react). Clone the whole repo."; exit 1 }

Step "2. Packages"
if ($CheckOnly) {
    Warn "Check only: nothing installed."
} else {
    Write-Host "  Python packages (requirements.txt)..."
    & python -m pip install --disable-pip-version-check -q -r (Join-Path $here "requirements.txt")
    if ($LASTEXITCODE -ne 0) { Bad "pip could not install requirements.txt (see the error above)." }
    Write-Host "  Node packages for the app (Electron)..."
    Push-Location $here; & npm install --no-audit --no-fund; $npm1 = $LASTEXITCODE; Pop-Location
    if ($npm1 -ne 0) { Bad "npm install failed in $here." }
    Write-Host "  Node packages for the canvas (viz2react)..."
    Push-Location $viz2react; & npm install --no-audit --no-fund; $npm2 = $LASTEXITCODE; Pop-Location
    if ($npm2 -ne 0) { Bad "npm install failed in $viz2react." }
}
& python -c "import fastapi, uvicorn, numpy, PIL, cv2, rapidocr_onnxruntime, faster_whisper" 2>$null
if ($LASTEXITCODE -eq 0) { Ok "Python packages" } else { Bad "Python packages missing: run setup without -CheckOnly." }
if (Test-Path (Join-Path $here "node_modules\electron\dist\electron.exe")) { Ok "Electron" } else { Bad "Electron missing: run setup without -CheckOnly." }
if (Test-Path (Join-Path $viz2react "node_modules\puppeteer-core")) { Ok "viz2react packages" } else { Bad "viz2react packages missing: run setup without -CheckOnly." }

Step "3. A Visualizer project to work in"
$project = Join-Path $here "workspace\AvenzaBank"
if (Test-Path (Join-Path $project "projectProperties.json")) {
    Ok "workspace\AvenzaBank"
} elseif ($CheckOnly) {
    Bad "workspace\AvenzaBank missing: run setup without -CheckOnly to copy the starter project."
} else {
    New-Item -ItemType Directory -Force (Join-Path $here "workspace") | Out-Null
    Copy-Item -Recurse (Join-Path $here "starter\AvenzaBank") $project
    Ok "workspace\AvenzaBank created from starter\AvenzaBank (your own copy: Save writes forms into it)"
}
Warn "Your own Visualizer workspaces can be added later from the app's home screen (+ Add workspace)."

Step "4. Other tools"
$browsers = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
              "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
              "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe")
if ($env:SAYWRIGHT_CHROME) { $browsers = @($env:SAYWRIGHT_CHROME) + $browsers }
$browser = $browsers | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if ($browser) { Ok "Browser for quality checks: $browser" } else { Bad "No Chrome or Edge found: install Chrome (used for quality checks and the React export)." }
try {
    $tags = Invoke-RestMethod "http://127.0.0.1:11434/api/tags" -TimeoutSec 2
    if ($tags.models.name -contains "qwen3:8b") { Ok "Ollama with qwen3:8b" }
    else { Warn "Ollama is running but qwen3:8b is not pulled. Optional: run 'ollama pull qwen3:8b' (about 5 GB) for commands the rules don't cover." }
} catch {
    Warn "Ollama not running. Optional: install it from ollama.com and run 'ollama pull qwen3:8b'; without it, only commands the rules understand work."
}
if (Test-Path "$env:ProgramFiles\Visualizer\Visualizer.bat") { Ok "Visualizer installed" } else { Warn "Visualizer not found in Program Files. Optional: needed only to open saved forms in Visualizer itself." }

Write-Host ""
if ($problems) {
    Write-Host "$problems thing(s) to fix above, then run setup again." -ForegroundColor Red
    exit 1
}
Write-Host "Ready. Start Saywright: double-click Saywright.cmd (desktop app) or Saywright-Chrome.cmd (in Chrome)." -ForegroundColor Green
Write-Host "Figma import asks for your own Figma token the first time (Figma > Settings > Security > Personal access tokens)."
