"""Demo preflight: is everything the 15-minute demo needs in place? Read-only; run it 30 minutes before.

    python demo/preflight.py            (from the saywright folder, with the app already open)

It checks the running app, the local speech and language models, the Figma token file (that it exists, never its
contents), that the demo's Figma screens build from the local cache with the network blocked, the Visualizer project,
and the backup images. Nothing in the app or the project is changed: the Figma check works on a temporary copy.
"""
import json
import pathlib
import shutil
import sys
import tempfile
import time
import urllib.request

APP = pathlib.Path(__file__).resolve().parent.parent
DEMO = APP / "demo"
KEY = "J8he6B5PNIVKtlBEPk0NWZ"
SCREENS = {"Choose product": ("191:2", "205:2", "188:88"), "Verify OTP": ("194:2", "208:2", "188:421"), "Welcome": ("190:2", "204:2", "188:3")}
results = []


def report(ok, what, detail=""):
    results.append(ok)
    print(f"  {'PASS' if ok is True else 'WARN' if ok is None else 'FAIL'}  {what}" + (f"  ({detail})" if detail else ""))


def get(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


print("Saywright demo preflight\n")

# 1. the app
try:
    st = get("http://127.0.0.1:8770/api/status")
    report(True, "Saywright backend answers on 127.0.0.1:8770")
    report(bool(st.get("stt")), "speech to text ready", st.get("stt_model", ""))
    report(bool(st.get("ollama")), "local model reachable", st.get("model", ""))
    report(pathlib.Path(st.get("project", "")).name == "AvenzaBank", "project is AvenzaBank", st.get("project", ""))
except OSError as e:
    report(False, "Saywright backend on 8770", f"not answering: start Saywright.cmd first ({e})")

# 2. Ollama has the fallback model (only used for sentences the rules don't cover)
try:
    names = [m["name"] for m in get("http://127.0.0.1:11434/api/tags")["models"]]
    report("qwen3:8b" in names, "Ollama has qwen3:8b", ", ".join(names))
except OSError:
    report(None, "Ollama not running", "the demo script never needs it, but start it so an unexpected sentence still works")

# 3. Whisper model on disk (speech works offline)
hub = pathlib.Path.home() / ".cache" / "huggingface" / "hub"
report(any(hub.glob("models--Systran--faster-whisper-base.en")), "Whisper base.en model cached", str(hub))

# 4. Figma token file exists (its contents are never read here)
tok = pathlib.Path.home() / ".saywright" / "figma_token.txt"
report(tok.exists(), "Figma token file present", str(tok))
limit = APP / "work" / "figma" / "_rate_limited.json"
if limit.exists():
    try:
        until = json.loads(limit.read_text(encoding="utf-8")).get("until", 0)
        report(until < time.time() or None, "Figma API not blocked",
               "blocked until " + time.strftime("%d %b %H:%M", time.localtime(until)) + ": cached screens still build" if until > time.time() else "")
    except ValueError:
        pass

# 5. the demo's Figma screens build from the cache, with the network blocked, on a copy of the skins and images
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP / "vision"))
tmp = pathlib.Path(tempfile.mkdtemp(prefix="saywright-preflight-"))
try:
    shutil.copytree(APP / "data" / "skins", tmp / "skins")
    shutil.copytree(APP / "data" / "images", tmp / "images")
    real_open = urllib.request.urlopen
    tried = []

    def blocked(*a, **k):
        tried.append(1)
        raise OSError("network blocked by preflight")

    urllib.request.urlopen = blocked
    import skinmaker  # noqa: F401
    import figma
    for name, ids in SCREENS.items():
        n = len(tried)
        t = time.time()
        try:
            res = figma.run({bp: f"https://www.figma.com/design/{KEY}/f?node-id={i}" for bp, i in zip(("desktop", "tablet", "mobile"), ids)},
                            cache=APP / "work" / "figma", library=tmp / "skins")
            ok = len(tried) == n and not res.get("missing_images")
            report(ok, f"Figma '{name}' builds offline", f"{len(res['lines'])} steps, {time.time() - t:.1f} s, icons missing {res.get('missing_images', 0)}")
        except Exception as e:      # noqa: BLE001  (any failure is a FAIL line, not a crash)
            report(False, f"Figma '{name}' builds offline", f"{type(e).__name__}: {str(e)[:120]}")
    urllib.request.urlopen = real_open
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# 6. Visualizer project and tools
proj = APP / "workspace" / "AvenzaBank"
report((proj / "projectProperties.json").exists(), "AvenzaBank Visualizer project present", str(proj))
report(pathlib.Path("C:/Program Files/Visualizer/Visualizer.bat").exists(), "Visualizer installed")
report(pathlib.Path("C:/Program Files/Google/Chrome/Application/chrome.exe").exists(), "Chrome installed (opens the React export)")

# 7. the demo kit
for f in ("01-send-money.txt", "figma-links.txt", "Saywright-demo-manual.html"):
    report((DEMO / f).exists(), f"demo kit: {f}")
shots = list((DEMO / "backup").glob("*.png"))
report(len(shots) >= 10, "backup images", f"{len(shots)} in demo/backup")

bad = results.count(False)
print(f"\n{'READY' if not bad else f'{bad} problem(s) to fix'}: {results.count(True)} pass, {results.count(None)} warn, {bad} fail")
sys.exit(1 if bad else 0)
