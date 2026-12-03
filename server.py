"""Saywright backend: voice/typed commands -> Visualizer form -> live React canvas. 127.0.0.1 only.

Started by the desktop shell (main.mjs); can also run alone:  python server.py   then open http://127.0.0.1:8770
Env:  SAYWRIGHT_PORT (default 8770), SAYWRIGHT_PROJECT (Visualizer project that "Save to Visualizer" writes into),
      VOICE_MODEL / VOICE_STT_MODEL as in visualizer-voice.

Reuses, without copying:
  ../visualizer-voice     rules, patterns, local model, Whisper, edit ops, session log (training data)
  ../visualizer-copilot   Form Spec, validator, .sm generator
  ../viz2react            Visualizer project -> React app (render_worker.mjs keeps it warm)

Three projects on disk:
  workspace/<Project>   the Visualizer project you save into (default: copy of committed AvenzaBank)
  work/canvas-project   scratch copy the canvas renders from; every command rewrites the form here, never in the real one
  work/canvas           viz2react output of the scratch project, served at /canvas/
"""
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from deps import dep  # noqa: E402  (beside this folder when developed here, lib/ in a clone)
VOICE = dep("visualizer-voice")
VIZ2REACT = dep("viz2react")
sys.path.insert(0, str(VOICE))

import uvicorn  # noqa: E402
from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from starlette.concurrency import run_in_threadpool  # noqa: E402

import voice  # noqa: E402  (puts visualizer-copilot on sys.path)
from vcp.catalogue import Catalogue  # noqa: E402
from vcp import templates as tmpl_mod  # noqa: E402
from vcp.attrs import RESP_BY_SPEC  # noqa: E402

from voice import interpret, stt  # noqa: E402
from voice import session as session_mod  # noqa: E402
from voice.export import export  # noqa: E402
from voice.ops import index as tree_index  # noqa: E402
from voice.skins import Skins  # noqa: E402
from vcp.sm_io import read_json, write_json  # noqa: E402
from vcp.spec import format_spec  # noqa: E402

# SAYWRIGHT_HOME: where data, workspace, work and exports live (default: this folder). A second instance for
# testing gets its own home so it never touches the running app's session or project.
HOME = pathlib.Path(os.environ.get("SAYWRIGHT_HOME", HERE))
DATA = HOME / "data"
session_mod.DATA = DATA          # Saywright's sessions go to saywright/data/sessions, same record format

CACHE_FILES = (".cacheEntities.json", ".cacheDependency.json")   # Visualizer caches absolute paths: never copy them
SOURCE = voice.COPILOT / "work" / "head" / "AvenzaBank"
DEFAULT_PROJECT = pathlib.Path(os.environ.get("SAYWRIGHT_PROJECT", HOME / "workspace" / "AvenzaBank"))
CANVAS_PROJECT = HOME / "work" / "canvas-project"
CANVAS = HOME / "work" / "canvas"
EXPORTS = HOME / "exports"
# forms Saywright created in the project: the only ones it may overwrite. This file is the default project's; every
# other project keeps its own under DATA/projects/<name>-<hash>/ (saved forms, specs, which session logs are its)
SAVED = DATA / "saved_forms.json"
REGISTRY = DATA / "workspaces.json"     # {"workspaces": [folder, ...], "current": the project last opened}
FONTS = HERE / "assets" / "fonts"         # design typefaces Saywright can ship into a project (Inter: from AvenzaApp, OFL)


def _project_fonts():
    """Figma family -> font file name, for the typefaces in assets/fonts ("Inter" -> "Inter-Regular")."""
    return {f.stem.split("-")[0]: f.stem for f in FONTS.glob("*.ttf")} if FONTS.is_dir() else {}


def _install_fonts(project):
    target = pathlib.Path(project) / "resources" / "fonts" / "Desktop_web"
    target.mkdir(parents=True, exist_ok=True)
    for f in FONTS.glob("*.ttf"):
        if not (target / f.name).exists():
            shutil.copyfile(f, target / f.name)




def _copy_project(src, dst):
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*CACHE_FILES, ".git"))


if not DEFAULT_PROJECT.exists() and SOURCE.exists():
    _copy_project(SOURCE, DEFAULT_PROJECT)
DATA.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(HERE))
import parts  # noqa: E402
from skinmaker import FORM_SKIN, SkinMaker, hex8 as skin_colour, parse as parse_skin, parse_breakpoint, parse_image  # noqa: E402
TRASH = DATA / "trash"              # deleted forms, so a delete can be undone: <stamp>__<form>/{form.sm, controller, spec}


def _trashed():
    return {p.name.split("__", 1)[1] for p in TRASH.iterdir() if p.is_dir() and "__" in p.name} if TRASH.exists() else set()


# ---------- workspaces and projects ----------
# A Visualizer workspace is a folder of project folders (each with projectProperties.json and themes/). Saywright works
# in one project at a time; opening another reloads its skins, components and widget defaults, and brings back the
# form that project was last on.
def _complete(p):
    p = pathlib.Path(p)
    return (p / "projectProperties.json").is_file() and (p / "themes").is_dir()


def _same(a, b):
    return str(pathlib.Path(a).resolve()).lower() == str(pathlib.Path(b).resolve()).lower()


def _registry():
    try:
        reg = json.loads(REGISTRY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        reg = {}
    reg.setdefault("workspaces", [])
    if not any(_same(w, DEFAULT_PROJECT.parent) for w in reg["workspaces"]):
        reg["workspaces"].insert(0, str(DEFAULT_PROJECT.parent))
    return reg


def _write_registry(reg):
    REGISTRY.write_text(json.dumps(reg, indent=1), encoding="utf-8")


def _is_default(p=None):
    return _same(p or PROJECT, DEFAULT_PROJECT)


def _project_home(p=None):
    """Saywright's own notes about a project (never inside the Visualizer project). None for the default project,
    whose files stay where they always were (data/saved_forms.json, data/specs)."""
    p = pathlib.Path(p or PROJECT)
    if _is_default(p):
        return None
    home = DATA / "projects" / f"{p.name}-{hashlib.sha1(str(p.resolve()).lower().encode()).hexdigest()[:8]}"
    home.mkdir(parents=True, exist_ok=True)
    return home


def _saved_file(p=None):
    home = _project_home(p)
    return SAVED if home is None else home / "saved_forms.json"


def _specs_dir(p=None):
    home = _project_home(p)
    return DATA / "specs" if home is None else home / "specs"


def _project_info(p=None):
    home = _project_home(p)
    try:
        return json.loads((home / "project.json").read_text(encoding="utf-8")) if home else {}
    except (OSError, ValueError):
        return {}


def _library(p=None):
    """Components and segment row templates Saywright made for a project (parts.py); the real project gets them on Save."""
    home = _project_home(p)
    return parts.Library((DATA if home is None else home) / "library")


def _template_roots(p=None):
    """Widget defaults are learned from forms: the project's own, plus the project it was created from."""
    p = pathlib.Path(p or PROJECT)
    roots = [p / "forms"]
    base = _project_info(p).get("base")
    if base and (pathlib.Path(base) / "forms").is_dir():
        roots.append(pathlib.Path(base) / "forms")
    return roots


def _logs_of(p):
    """The session logs of a project, oldest first. Logs another project claimed are not the default project's."""
    logs = [x for x in sorted((DATA / "sessions").glob("*.jsonl")) if x.stem.split("_", 2)[-1] not in _trashed()]
    claimed = set()
    for f in (DATA / "projects").glob("*/logs.json") if (DATA / "projects").is_dir() else []:
        try:
            claimed |= set(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    if _is_default(p):
        return [x for x in logs if x.name not in claimed]
    mine = _project_home(p) / "logs.json"
    names = set(json.loads(mine.read_text(encoding="utf-8"))) if mine.exists() else set()
    return [x for x in logs if x.name in names]


_claimed_log = {"name": None}


def _claim_log():
    """The session's log belongs to the open project (called on every state reply; a new form starts a new log)."""
    name = session.log_path.name
    if name == _claimed_log["name"]:
        return
    _claimed_log["name"] = name
    home = _project_home()
    if home is None:
        return
    f = home / "logs.json"
    names = set(json.loads(f.read_text(encoding="utf-8"))) if f.exists() else set()
    if name not in names:
        f.write_text(json.dumps(sorted(names | {name})), encoding="utf-8")


def _load_project(path):
    """Open a project: its skins, components and widget defaults, a fresh scratch copy for the canvas, and the form
    it was last on (its latest session log replayed)."""
    global PROJECT, catalogue, skins, maker, session
    path = pathlib.Path(path)
    if not _complete(path):
        raise ValueError(f"{path} is not a complete Visualizer project (no projectProperties.json or themes/).")
    PROJECT = path
    _copy_project(PROJECT, CANVAS_PROJECT)
    catalogue = Catalogue(PROJECT)
    _library().install(CANVAS_PROJECT)     # Saywright's own components and row templates for this project
    if (HERE / "assets" / "fonts").is_dir():
        _install_fonts(CANVAS_PROJECT)     # design typefaces (Inter) for forms built from Figma Auto Layout
    _library().register(catalogue)
    skins = Skins(catalogue, PROJECT, tmpl_mod.build(_template_roots())[0])
    session_mod.Session.roles = skins.roles
    maker = SkinMaker(PROJECT, CANVAS_PROJECT, DATA / "skins", catalogue, skins, read_json, write_json)   # before replay: logs name skins
    for dep in (_library().dir / "userwidgets").glob("*/uwDependencies.json"):     # library components' pictures
        for name in read_json(dep).get("media", []):
            maker.copy_image(name)
    session = session_mod.Session(catalogue)
    logs = _logs_of(PROJECT)
    if logs:
        try:
            session.replay(logs[-1])   # pick up where this project was left
        except Exception as e:      # a log that cannot be replayed must never stop the app: start on an empty form
            print(f"Saywright: could not restore {logs[-1].name} ({e}); starting a new form. The log is kept.", flush=True)
            session = session_mod.Session(catalogue)
    # pictures the replayed form names (Figma icons, cropped images, a component copy's own icon): the canvas copy was
    # just made from the project, which has them only once the form is saved
    for name in set(re.findall(r"\b((?:aiv|fig)[0-9a-f]{10}\.png)\b", format_spec(session.root))):
        maker.copy_image(name)
    _claimed_log["name"] = None
    reg = _registry()
    reg["current"] = str(PROJECT)
    _write_registry(reg)


PROJECT = DEFAULT_PROJECT
_start = pathlib.Path(_registry().get("current") or DEFAULT_PROJECT)
if os.environ.get("SAYWRIGHT_PROJECT") or not _complete(_start):
    _start = DEFAULT_PROJECT
if not _complete(_start):
    # e.g. a temp folder cleaned out under a test instance: forms/ left, themes gone -> every skin "does not exist"
    raise SystemExit(f"{_start} is not a complete Visualizer project (no projectProperties.json or themes/). "
                     f"Restore it, point SAYWRIGHT_PROJECT at a project, or on a new machine run setup.ps1 (it copies starter/AvenzaBank).")
_load_project(_start)


def _saved():
    f = _saved_file()
    return set(json.loads(f.read_text(encoding="utf-8"))) if f.exists() else set()


def _repair_saved_forms():
    """Forms Saywright saved before 2026-11-10 have flexes that stack on tablet or mobile with a preferred height but no
    autogrow: Visualizer gives them 220dp and what is inside runs over the next section. Turn autogrow on in those forms
    only (Saywright's own, never the project's other forms). Visualizer rebuilds its caches; reopen the project."""
    if str(HERE / "vision") not in sys.path:
        sys.path.insert(0, str(HERE / "vision"))
    import vizlint
    fixed = []
    for form in sorted(_saved()):
        folder = PROJECT / "forms" / "desktop" / f"{form}.sm"
        for issue in vizlint.lint(folder) if folder.is_dir() else []:
            if issue["rule"] != "grow":
                continue
            path = folder / f"{issue['id']}.json"
            w = read_json(path)
            w["autogrowmode"] = 1
            write_json(path, w)
            fixed.append(f"{form}.{issue['id']}")
    if fixed:
        for cache in CACHE_FILES:
            (PROJECT / cache).unlink(missing_ok=True)
        print(f"Repaired {len(fixed)} flexes so they grow with their content in Visualizer: {', '.join(fixed[:12])}"
              f"{' …' if len(fixed) > 12 else ''}. Reopen the project in Visualizer.", flush=True)
    return fixed


try:
    _repair_saved_forms()
except Exception as e:      # noqa: BLE001  (a repair must never stop the app starting)
    print(f"Could not check saved forms: {e}", flush=True)


class Renderer:
    """viz2react in a warm Node process (render_worker.mjs), one request at a time."""

    def __init__(self):
        self.proc, self.lock, self.seq = None, threading.Lock(), 0

    def _start(self):
        self.proc = subprocess.Popen(["node", str(HERE / "render_worker.mjs")], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
        json.loads(self.proc.stdout.readline())   # {"ready": true}

    def render(self, project, out_dir, forms=None):
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                self._start()
            self.seq += 1
            req = {"id": self.seq, "project": str(project), "outDir": str(out_dir), "forms": forms}
            self.proc.stdin.write(json.dumps(req) + "\n")
            self.proc.stdin.flush()
            while True:
                line = self.proc.stdout.readline()
                if not line:
                    self.proc = None
                    return {"ok": False, "error": "render worker stopped"}
                reply = json.loads(line)
                if reply.get("id") == self.seq:
                    return reply


renderer = Renderer()


class Measurer:
    """vision/measure_worker.mjs: one headless Chrome for widget boxes and the quality check. Starting Chrome was most of
    each measurement (2.3 s, 1.8 of it the start), and a Figma build's fit and checks make 15-25 of them."""

    def __init__(self):
        self.proc, self.lock, self.seq = None, threading.Lock(), 0

    def _start(self):
        self.proc = subprocess.Popen(["node", str(HERE / "vision" / "measure_worker.mjs")], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
        json.loads(self.proc.stdout.readline())   # {"ready": true}

    def ask(self, req):
        with self.lock:
            try:
                if self.proc is None or self.proc.poll() is not None:
                    self._start()
                self.seq += 1
                self.proc.stdin.write(json.dumps({**req, "id": self.seq}) + "\n")
                self.proc.stdin.flush()
                while True:
                    line = self.proc.stdout.readline()
                    if not line:
                        self.proc = None
                        return None
                    reply = json.loads(line)
                    if reply.get("id") == self.seq:
                        return reply["result"] if reply.get("ok") else None
            except (OSError, ValueError):
                self.proc = None
                return None


measurer = Measurer()


def _boxes(form, widths):
    """{width: {id: box...}} of the canvas form (vision/boxes.mjs); widths "768,360". None when it cannot be measured."""
    ws = [int(w) for w in str(widths).split(",") if w]
    res = measurer.ask({"op": "boxes", "app": str(CANVAS), "form": form, "widths": ws})
    if res is not None:
        return res
    done = subprocess.run(["node", str(HERE / "vision" / "boxes.mjs"), str(CANVAS), form, ",".join(map(str, ws))],   # the one-shot way
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    return json.loads(done.stdout) if not done.returncode else None


def _check(form, out):
    """The quality check (vision/check.mjs) of the canvas form at 1366/1024/640/360: {"widths": {...}}, or None."""
    res = measurer.ask({"op": "check", "app": str(CANVAS), "form": form, "out": str(out)})
    if res is not None:
        return res
    done = subprocess.run(["node", str(HERE / "vision" / "check.mjs"), str(CANVAS), form, str(out)],
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    return json.loads(done.stdout) if not done.returncode else None
canvas = {"version": 0, "ms": None, "error": None, "form": None}


def _refresh_canvas():
    """Write the form into the scratch project exactly as Save would, then render it with viz2react."""
    t = time.time()
    try:
        info = export(session.root, catalogue, CANVAS_PROJECT, template_roots=_template_roots())
    except Exception as e:  # the generator refused the tree: keep the last good canvas
        canvas.update(error=f"Could not build the form: {e}")
        return
    reply = renderer.render(CANVAS_PROJECT, CANVAS, [session.root.id])
    canvas.update(version=canvas["version"] + 1, ms=round((time.time() - t) * 1000), form=session.root.id,
                  error=None if reply.get("ok") else reply.get("error", "render failed").splitlines()[0],
                  widgets=info["widgets"], render_ms=reply.get("ms"))


def _state():
    _claim_log()
    return {**session.state(), "canvas": dict(canvas), "project": PROJECT.name}


app = FastAPI(title="Saywright")
app.mount("/ui", StaticFiles(directory=HERE / "ui"), name="ui")
CANVAS.mkdir(parents=True, exist_ok=True)
app.mount("/canvas", StaticFiles(directory=CANVAS, html=True), name="canvas")


@app.middleware("http")
async def local_only(request, call_next):
    if request.client and request.client.host not in ("127.0.0.1", "::1"):
        return JSONResponse({"error": "local only"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-cache"   # the canvas files change after every command
    return response


@app.get("/")
def index():
    return FileResponse(HERE / "ui" / "index.html")


@app.get("/api/status")
def status():
    try:
        urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=2)
        ollama = True
    except OSError:
        ollama = False
    return {"stt": stt.available(), "stt_model": stt.MODEL_NAME, "model": interpret.MODEL, "ollama": ollama,
            "project": str(PROJECT), "project_name": PROJECT.name, "workspace": PROJECT.parent.name, "components": session.components,
            "forms": sorted(p.stem for p in (PROJECT / "forms" / "desktop").glob("*.sm")),
            "saved": sorted(_saved()), "problems": catalogue.problems()}


@app.get("/api/state")
def state():
    if canvas["form"] != session.root.id:
        _refresh_canvas()
    return _state()


# A build (image or Figma prompt, source "image") adds each widget to the selection the previous step left. A click on
# the canvas or the widget list during the build changed that selection, and the next steps went inside the clicked
# widget (frmPersonalAddressEmployment 2026-12-01: Emirate and Building fields inside Full name, Place of birth inside
# Date of birth). So a build keeps its own place: the selection after its last step, whatever was clicked since.
_build_cursor = {}


@app.post("/api/command")
async def command(req: Request):
    body = await req.json()
    building = body.get("source") == "image"
    if building and _build_cursor.get("form") == session.root.id:
        session.selected = _build_cursor.get("selected")
    before = session.root
    try:
        res = await _command(body)
        if not building and res.get("ok") is not False and session.root is not before and session.root.id == before.id:
            note = _sync_twins(before)
            if note:
                res = {**res, "say": f"{res.get('say', '')} {note}".strip(), **_state()}
        return res
    finally:
        if building:
            _build_cursor.update(form=session.root.id, selected=session.selected)
        else:
            _build_cursor.clear()


async def _command(body):
    text = (body.get("text") or "").strip()
    if not text:
        return {"say": "Say or type a command.", "ok": False, **_state()}
    # refresh false: a step inside a long prompt; rendering every step would take most of the time
    refresh = body.get("refresh", True)
    source = body.get("source", "typed")
    if source == "voice":       # the review box already showed the cleaned sentence; cleaning twice changes nothing
        text, _notes = speech.clean(text, tree_index(session.root).keys())
    wanted = DELETE_FORM.match(text)
    if wanted:      # said or typed: it only opens the confirmation, so a misheard word cannot delete a form
        name = wanted.group(1)
        form = session.root.id if not name else (name if re.fullmatch(r"frm[A-Z0-9]\w*", name) else "frm" + "".join(w.capitalize() for w in _form_words(name).split()))
        # "delete the form field" is about a widget: only a name that really is a form, or says frm..., comes here
        if not name or form == session.root.id or form in _saved() or re.fullmatch(r"frm[A-Z0-9]\w*", name):
            return {"ok": True, "path": "form", "say": f"Confirm deleting {form}.", "ask_delete": form, **_state()}
    asked = parse_skin(text)
    if asked:
        return {**_skin_command(asked, refresh), **_state()}
    made = _parts_command(text)
    if made:
        return {**made, **_state()}
    for answer in (_widget_command(text), _breakpoint_command(text), _form_skin_command(text), _image_command(text),
                   _look_command(text), _align_command(text), _size_command(text)):
        if answer:
            if answer["ok"] and refresh:
                _refresh_canvas()
            return {**answer, **_state()}
    # the local model only when the user said so: it takes minutes on this laptop's CPU
    result = session.handle(text, source, body.get("stt_ms"), allow_model=bool(body.get("allow_model")))
    if result.get("ok"):
        _size_new_components(result.get("ops") or [])
    if result.get("export"):
        result.update(_save())
    if result.get("ok") and refresh:
        _refresh_canvas()
    return {**result, **_state()}


import speech  # noqa: E402


@app.post("/api/speech/clean")
async def speech_clean(req: Request):
    """What speech-to-text heard -> the sentence the rules know, shown in the review box before anything runs."""
    body = await req.json()
    text, notes = speech.clean(body.get("text") or "", tree_index(session.root).keys())
    return {"text": text, "notes": notes}


# "border radius should be 12", "radius 12", "make the text white", "background violet", "font size 15", "make it bold":
# one property of the selected widget's look. The rest of its skin stays (a new skin = its look with that one change).
LOOK_KEYS = {"border radius": "radius", "corner radius": "radius", "radius": "radius", "corners": "radius", "corner": "radius",
             "background colour": "background", "background color": "background", "background": "background", "bg": "background",
             "text colour": "text", "text color": "text", "font colour": "text", "font color": "text", "text": "text",
             "font size": "size", "text size": "size", "size": "size",
             "border colour": "border", "border color": "border", "border width": "border width", "border": "border"}
LOOK_SAID = re.compile(r"^(?:(?:set|make|change|update|give)\s+)?(?:the\s+|its\s+|this\s+|it\s+)?(?:(?:widget|it|this)'?s?\s+)?("
                       + "|".join(sorted(map(re.escape, LOOK_KEYS), key=len, reverse=True))
                       + r")\s+(?:of\s+(?:this|it)\s+)?(?:to\s+|is\s+|as\s+|=\s*)?(#?[0-9a-z]+(?:\s+at\s+\d{1,3}\s*%)?(?:\s+to\s+#?[0-9a-z]+)?)\s*(?:px|dp)?[.!]?$", re.I)
BOLD_SAID = re.compile(r"^(?:make|set)\s+(?:it|this|the text|its text)\s+(bold|not bold|normal|regular|unbold)[.!]?$", re.I)


def _look_command(text):
    t = text.strip()
    m, b = LOOK_SAID.match(t), BOLD_SAID.match(t)
    if not m and not b:
        return None
    node = _selected_node()
    if node is None:
        return {"ok": False, "path": "skin", "say": "Select a widget first, so I know whose look to change."}
    if node.type in ("form",):
        return None
    if m:
        key, value = LOOK_KEYS[m.group(1).lower()], m.group(2)
        if key in ("radius", "size", "border width") and not value.isdigit():
            return None
        if key not in ("radius", "size", "border width") and (value.isdigit() or not all(
                skin_colour(c) for c in re.split(r"\s+to\s+", value))):
            return None     # "change the text to Welcome" is new words, not a colour: the rules handle it
        asked = parse_skin(f"give it a new skin with {key} {value}")
        change = dict(asked["spec"]) if asked and not asked.get("empty") else None
        if not change:
            return None
    else:
        change = {"bold": b.group(1).lower() == "bold"}
    look = widget_mod.look_of(maker, node.attrs.get("skin"))
    if "bg" in change and "bg2" not in change:
        look.pop("bg2", None)
        look.pop("angle", None)
    spec = {**look, **change, "wType": WTYPE.get(node.type, "FlexContainer")}
    return _skin_command({"spec": spec, "apply": True})


# "make it 200 dp wide", "make the button 48dp tall", "make this 50% wide": the selected widget's size
SIZE_SAID = re.compile(r"^(?:make|set)\s+(?:it|this|the\s+(\w+(?:\s+box)?))\s+(\d+(?:\.\d+)?)\s*(dp|px|%|percent)\s+(wide|tall|high)[.!]?$", re.I)
TYPE_SAID = {"button": "button", "label": "label", "text": "label", "flex": "flex", "box": "flex", "panel": "flex", "card": "flex",
             "container": "flex", "image": "image", "text box": "textbox", "textbox": "textbox", "field": "textbox", "dropdown": "listbox"}


def _size_command(text):
    m = SIZE_SAID.match(text.strip())
    if not m:
        return None
    node = _selected_node()
    if node is None:
        return {"ok": False, "path": "panel", "say": "Select a widget first."}
    said = (m.group(1) or "").lower()
    if said and TYPE_SAID.get(said, said) != node.type and not (said in ("flex", "box", "panel", "card", "container") and node.type == "scrollflex"):
        return None      # "the button" while a label is selected: let the rules find the button
    unit = "%" if m.group(3).lower() in ("%", "percent") else "dp"
    key = "w" if m.group(4).lower() == "wide" else "h"
    value = f"{m.group(2)}{unit}"
    result = session.edit([{"op": "set", "id": node.id, "attrs": {key: value}}], f"panel: {node.id} {key}={value}")
    say = f"{node.id}: {'width' if key == 'w' else 'height'} {value}." if result.get("ok") else result.get("say")
    return {**result, "path": "panel", "say": say}


# "center align this", "align the text of this to the right", "left align it": the text inside the selected widget
ALIGN_SAID = re.compile(r"^(?:(center|centre|left|right)[\s-]*align(?:ed)?\s+(?:the\s+text\s+(?:of|in)\s+)?(?:this|it|the text)(?:\s+(?:to\s+)?(?:the\s+)?(?:center|centre|left|right))?"
                        r"|align\s+(?:the\s+text\s+(?:of|in)\s+)?(?:this|it|the text)\s+(?:to\s+)?(?:the\s+)?(center|centre|left|right))[.!]?$", re.I)
ALIGN_CODE = {"left": 4, "center": 5, "centre": 5, "right": 6}


def _align_command(text):
    m = ALIGN_SAID.match(text.strip())
    if not m:
        return None
    node = _selected_node()
    if node is None:
        return {"ok": False, "path": "panel", "say": "Select a widget first."}
    if node.type not in ("label", "button", "textbox", "textarea", "listbox", "calendar", "richtext"):
        return None      # a container: "centre this" moves it (arrange), not its text
    side = (m.group(1) or m.group(2)).lower()
    result = session.edit([{"op": "set", "id": node.id, "attrs": {"align": ALIGN_CODE[side]}}], f"panel: {side} align {node.id}")
    say = f"{node.id}: text aligned {side}." if result.get("ok") else result.get("say")
    return {**result, "path": "panel", "say": say}


# ---------- what a widget is for: change it into another kind, or move it ----------
import widgets as widget_mod  # noqa: E402

KIND_WORDS = {"text box": "textbox", "textbox": "textbox", "text field": "textbox", "input": "textbox", "field": "textbox",
              "password": "password", "password box": "password", "password field": "password",
              "dropdown": "dropdown", "drop down": "dropdown", "list box": "dropdown", "select": "dropdown", "picker": "dropdown",
              "date picker": "date", "date": "date", "calendar": "date", "button": "button", "link": "link", "label": "label",
              "text": "label", "checkbox": "checkbox", "check box": "checkbox", "tick box": "checkbox", "radio": "radio",
              "radio button": "radio", "radio option": "radio", "switch": "switch", "toggle": "switch"}
# "make this a dropdown", "turn lblEmail into a text box", "change it to a date picker", "convert that to a link"
CONVERT = re.compile(r"^(?:please\s+)?(?:make|turn|change|convert)\s+(this|it|that|[A-Za-z]\w*)\s+(?:(?:in)?to\s+)?(?:a |an )?(" +
                     "|".join(sorted(map(re.escape, KIND_WORDS), key=len, reverse=True)) + r")(?:\s+widget)?[.!]?$", re.I)
ARRANGE_SAID = [(re.compile(r"^(?:please\s+)?move\s+(?:this|it)\s+up[.!]?$", re.I), "up"),
                (re.compile(r"^(?:please\s+)?move\s+(?:this|it)\s+down[.!]?$", re.I), "down"),
                (re.compile(r"^(?:please\s+)?(?:move|take)\s+(?:this|it)\s+out(?:\s+of\s+(?:the|its)\s+(?:container|flex|row|column))?[.!]?$", re.I), "out"),
                (re.compile(r"^(?:please\s+)?put\s+(?:this|it)\s+(?:in\s+a\s+row|side by side)\s+with\s+the\s+next(?:\s+one)?[.!]?$", re.I), "row"),
                (re.compile(r"^(?:please\s+)?put\s+(?:this|it)\s+in\s+a\s+column\s+with\s+the\s+next(?:\s+one)?[.!]?$", re.I), "column"),
                (re.compile(r"^(?:please\s+)?unwrap\s+(?:this|it)[.!]?$", re.I), "unwrap"),
                (re.compile(r"^(?:please\s+)?(?:centre|center)\s+(?:this|it)[.!]?$", re.I), "center")]


def _widget(wid):
    idx = tree_index(session.root)
    if not wid or wid not in idx:
        return None, None, None, idx
    node, parent = idx[wid]
    grand = idx[parent.id][1] if parent is not None and parent.id in idx else None
    return node, parent, grand, idx


def _convert(wid, to):
    node, parent, _g, idx = _widget(wid)
    if node is None or parent is None:
        return {"ok": False, "say": "Select a widget first."}
    try:
        after = widget_mod._after(parent, node)
        ops, new_id, note = widget_mod.convert(node, parent, idx, to, maker, after)
    except ValueError as e:
        return {"ok": False, "say": str(e)}
    result = session.edit(ops, f"panel: change {wid} into a {widget_mod.KINDS[to][1].lower()}")
    if result["ok"]:
        session.select(new_id)
        _refresh_canvas()
        result["say"] = f"{wid} is now a {widget_mod.KINDS[to][1].lower()}, {new_id}." + (f" {note}" if note else "")
        result["selected_new"] = new_id
    return result


def _arrange(wid, action):
    node, parent, grand, idx = _widget(wid)
    if node is None:
        return {"ok": False, "say": "Select a widget first."}
    try:
        ops, sel, say = widget_mod.arrange(node, parent, grand, idx, action)
    except ValueError as e:
        return {"ok": False, "say": str(e)}
    if not ops:
        return {"ok": False, "say": say}
    result = session.edit(ops, f"panel: {widget_mod.ARRANGE[action].lower()} {wid}")
    if result["ok"]:
        session.select(sel)
        _refresh_canvas()
        result["say"] = say
    return result


@app.get("/api/widget/options")
def widget_options(id: str):
    """Every kind this widget could be, the likely ones first with the reason, and the ways to arrange it."""
    node, parent, _g, _idx = _widget(id)
    if node is None:
        return {"ok": False, "say": f"There is no widget {id}."}
    return {"ok": True, "id": id, "kinds": widget_mod.options(node, parent, maker, _idx) if parent is not None else [],
            "arrange": [{"action": k, "title": v} for k, v in widget_mod.ARRANGE.items()]}


@app.post("/api/widget/convert")
async def widget_convert(req: Request):
    body = await req.json()
    return {**_convert(body.get("id"), body.get("to")), **_state()}


@app.post("/api/widget/arrange")
async def widget_arrange(req: Request):
    body = await req.json()
    return {**_arrange(body.get("id"), body.get("action")), **_state()}


def _widget_command(text):
    """"make this a dropdown", "turn lblEmail into a text box", "move it up", "put it in a row with the next one"."""
    m = CONVERT.match(text)
    if m:
        who = m.group(1)
        wid = session.state().get("selected") if who.lower() in ("this", "it", "that") else who
        return {**_convert(wid, KIND_WORDS[m.group(2).lower()]), "path": "widget"}
    for rx, action in ARRANGE_SAID:
        if rx.match(text):
            return {**_arrange(session.state().get("selected"), action), "path": "widget"}
    return None


@app.post("/api/transcribe")
async def transcribe(req: Request):
    if not stt.available():
        return JSONResponse({"error": "Local speech-to-text is not installed (faster-whisper). Type the command instead."},
                            status_code=503)
    text, ms = stt.transcribe(await req.body())
    return {"text": text, "ms": ms}


@app.post("/api/undo")
def undo():
    result = session.undo()
    if result.get("ok"):
        _refresh_canvas()
    return {**result, **_state()}


@app.post("/api/select")
async def select(req: Request):
    session.select((await req.json()).get("id"))
    return _state()


WTYPE = {"form": "Form", "flex": "FlexContainer", "scrollflex": "FlexScrollContainer", "label": "Label", "button": "Button",
         "textbox": "TextField", "textarea": "TextArea", "listbox": "ListBox", "calendar": "Calendar", "image": "Image",
         "segment": "Segment", "component": "UserWidgetInstance", "richtext": "RichText"}


def _skin_usage():
    """How often each skin is used on the project's own forms: the panel lists the project's habits first."""
    from collections import Counter
    from vcp.sm_io import read_sm
    use = Counter()
    for sm in (PROJECT / "forms").glob("*/*.sm"):
        for w in read_sm(sm).values():
            if w.get("_skin_"):
                use[catalogue.skin_name(w["_skin_"])] += 1
    return use


@app.get("/api/props-meta")
def props_meta():
    """What the properties panel needs: skins per widget type (most used first) with preview CSS, style roles."""
    use = _skin_usage()
    payload = skins.payload()
    by_type = {}
    for info in catalogue.skins.values():
        by_type.setdefault(info.get("wType"), set()).add(info["name"])
    default_names = {t: catalogue.skin_name(k) for t, k in skins.defaults.items()}
    return {"wtype": WTYPE, "roles": skins.roles, "defaults": default_names, "css": payload["by_name"],
            "forkable": sorted(FORKABLE), "breakpoints": BREAKPOINTS, "created": sorted(maker.names),
            "skins": {t: sorted(names, key=lambda n: (-use[n], n.lower())) for t, names in by_type.items() if t},
            "used": {n: c for n, c in use.items() if c}}


# Visualizer desktop web breakpoints (Form breakpointInfo): b1 <= 1366, b2 <= 1024, b3 <= 640; wider = base values
BREAKPOINTS = {"b1": 1366, "b2": 1024, "b3": 640}
FORKABLE = set(RESP_BY_SPEC)   # properties Visualizer can hold per breakpoint (responsiveData.bN)


def _fork(wid, attrs, bp):
    """Breakpoint forking on: forkable properties become bN.<prop> overrides (null removes the override).
    Off: the base value changes AND that property's overrides are removed, so the change shows on every screen.
    Returns (attrs, note)."""
    found = tree_index(session.root).get(wid)
    node_attrs = found[0].attrs if found else {}
    if bp:
        shared = sorted(k for k in attrs if k not in FORKABLE)
        out = {(f"{bp}.{k}" if k in FORKABLE else k): v for k, v in attrs.items()}
        note = f" {', '.join(shared)} cannot differ per screen in Visualizer, so it changed on all screens." if shared else ""
        return out, note
    out, cleared = dict(attrs), []
    for k in attrs:
        for b in BREAKPOINTS:
            if f"{b}.{k}" in node_attrs:
                out[f"{b}.{k}"] = None
                cleared.append(f"{b}.{k}")
    note = f" Removed screen-specific values: {', '.join(cleared)}." if cleared else ""
    return out, note


@app.post("/api/edit")
async def edit(req: Request):
    """Properties panel: {id, attrs: {name: value | null}, bp?: "b1"|"b2"|"b3" (breakpoint forking), rename?: newId,
    remove?: true} -> one undoable edit."""
    body = await req.json()
    wid = body.get("id")
    bp = body.get("bp") if body.get("bp") in BREAKPOINTS else None
    ops, label, note = [], [], ""
    if body.get("remove"):
        ops.append({"op": "remove", "id": wid})
        label.append(f"remove {wid}")
    elif body.get("move"):
        # drag and drop in the widget list: {parent, after}; after null = first in parent. Order is structural, so
        # it is the same on every breakpoint (Visualizer has no per-breakpoint child order).
        mv = body["move"]
        ops.append({"op": "move", "id": wid, "parent": mv.get("parent"), "after": mv.get("after")})
        label.append(f"move {wid} into {mv.get('parent')} after {mv.get('after') or '(first)'}")
    else:
        attrs = body.get("attrs") or {}
        if attrs:
            attrs, note = _fork(wid, attrs, bp)
            ops.append({"op": "set", "id": wid, "attrs": attrs})
            label.append(f"set {wid} " + " ".join(f"{k}={v}" for k, v in attrs.items()))
        if body.get("rename") and body["rename"] != wid:
            ops.append({"op": "rename", "id": wid, "to": body["rename"]})
            label.append(f"rename {wid} to {body['rename']}")
    if not ops:
        return {"say": "Nothing to change.", "ok": False, **_state()}
    before = session.root
    result = session.edit(ops, "panel: " + "; ".join(label))
    if result["ok"] and note:
        result["say"] += note
    if result["ok"]:
        twins = _sync_twins(before)
        if twins:
            result["say"] += " " + twins
    if body.get("remove") and result["ok"]:
        session.select(None)
    if result["ok"]:
        _refresh_canvas()
    return {**result, **_state()}


@app.post("/api/new")
async def new(req: Request):
    form_id = ((await req.json()).get("id") or "frmNewForm").strip()
    if not form_id.isidentifier():
        return {"say": f"{form_id} is not a valid form id (letters, digits and _ only).", "ok": False, **_state()}
    session.start(form_id)
    _refresh_canvas()
    return {"say": f"Started {form_id}.", "ok": True, **_state()}


@app.post("/api/open")
async def open_form(req: Request):
    """Load a form Saywright saved earlier back into the session (its .sm read back as a Form Spec)."""
    form_id = (await req.json()).get("id")
    if form_id not in _saved():
        return {"say": f"{form_id} was not made in Saywright; only those can be reopened for now.", "ok": False, **_state()}
    spec_file = _specs_dir() / f"{form_id}.spec"   # written by every save
    if not spec_file.exists():
        return {"say": f"No saved spec for {form_id}.", "ok": False, **_state()}
    session.load_spec(spec_file.read_text(encoding="utf-8"))
    _refresh_canvas()
    return {"say": f"Opened {form_id}.", "ok": True, **_state()}


@app.post("/api/save")
def save():
    return {**_save(), **_state()}


def _save():
    form_id = session.root.id
    saved = _saved()
    if (PROJECT / "forms" / "desktop" / f"{form_id}.sm").exists() and form_id not in saved:
        return {"say": f"{form_id} already exists in {PROJECT.name} and was not made here, so I won't overwrite it. "
                       f"Start a new form with another name.", "ok": False}
    try:
        parts_saved = _library().publish(session.root, PROJECT, maker)   # components and row templates the form uses
        info = export(session.root, catalogue, PROJECT, spec_dir=_specs_dir(), template_roots=_template_roots())
    except Exception as e:
        return {"say": f"Save failed: {e}", "ok": False}
    new_skins = maker.publish((_specs_dir() / f"{form_id}.spec").read_text(encoding="utf-8"))
    # a skin naming a design typeface Saywright ships (Inter): the font file goes into the project with it
    fonts = set(_project_fonts().values())
    if fonts and any((read_json(DATA / "skins" / f"{nm}.json").get("desktopweb") or {}).get("font_name") in fonts
                     for nm in new_skins if (DATA / "skins" / f"{nm}.json").exists()):
        _install_fonts(PROJECT)
    for f in CACHE_FILES:   # Visualizer rebuilds its caches; stale ones hide new forms
        (PROJECT / f).unlink(missing_ok=True)
    _saved_file().write_text(json.dumps(sorted(saved | {form_id})), encoding="utf-8")
    session.mark_export({"form_dir": info["form_dir"], "widgets": info["widgets"]})
    with_skins = f" and {len(new_skins)} new skin{'s' if len(new_skins) != 1 else ''}" if new_skins else ""
    if parts_saved:
        with_skins += f", with {', '.join(x.split('.')[-1] for x in parts_saved)}"
    return {"say": f"Saved {form_id} ({info['widgets']} widgets{with_skins}) to {PROJECT.name}. Open the project in Visualizer to see it.",
            "ok": True, "save_info": info}


@app.post("/api/export-react")
async def export_react(req: Request):
    """The saved Visualizer project -> a standalone React app (viz2react). scope: 'form' or 'project'."""
    scope = (await req.json()).get("scope", "form")
    form_id = session.root.id
    if form_id not in _saved():
        return {"say": "Save the form to Visualizer first; the React export is made from the saved project.", "ok": False}
    out = EXPORTS / (f"{PROJECT.name}-{form_id}-react" if scope == "form" else f"{PROJECT.name}-react")
    reply = renderer.render(PROJECT, out, [form_id] if scope == "form" else None)
    if not reply.get("ok"):
        return {"say": f"React export failed: {reply.get('error', '').splitlines()[0]}", "ok": False}
    rep = reply["report"]
    return {"say": f"React app written: {len(rep['forms'])} form(s), {rep['skins']} skins, in {reply['ms']} ms.",
            "ok": True, "react_info": {"dir": str(out), "index": str(out / "index.html"), "forms": len(rep["forms"]),
                                       "start": rep.get("startForm"), "ms": reply["ms"]}}


def _selected_node():
    selected = session.state().get("selected")
    found = tree_index(session.root).get(selected) if selected else None
    return found[0] if found else None


def _breakpoint_command(text):
    """"on mobile, flxRow: layout vertical, width 100%": a value for one breakpoint only, the same as Forking in the panel."""
    asked = parse_breakpoint(text)
    if not asked:
        return None
    if asked.get("bad"):
        return {"ok": False, "path": "breakpoint", "say": f"I can't set '{asked['bad']}'. Use layout, width, height, top, left, right, bottom, visible or skin."}
    result = session.edit([{"op": "set", "id": asked["id"], "attrs": asked["attrs"]}], f"panel: {text}")
    return {**result, "path": "breakpoint"}


def _image_command(text):
    """"add image imgLogo from aiv12.png, width 30dp, ...": a piece the image agent cropped from the screenshot."""
    asked = parse_image(text)
    if not asked:
        return None
    if not maker.copy_image(asked["attrs"]["src"]):
        return {"ok": False, "path": "image", "say": f"There is no image called {asked['attrs']['src']}."}
    result = session.edit([{"op": "add", "type": "image", "id": asked["id"], "attrs": asked["attrs"]}], f"panel: {text}")
    return {**result, "path": "image"}


def _form_skin_command(text):
    m = FORM_SKIN.match(text.strip())
    if not m:
        return None
    result = session.edit([{"op": "set", "id": session.root.id, "attrs": {"skin": m.group(1)}}], f"panel: {text}")
    return {**result, "path": "skin"}


def _skin_command(asked, refresh=True):
    """"create a flex skin called sknCard with background violet to cyan, radius 20" and "give it a new skin with ..."."""
    t = time.time()
    spec = dict(asked["spec"])
    node = _selected_node()
    if asked.get("empty"):
        return {"ok": False, "path": "skin", "say": "Tell me the look, e.g. background violet to cyan, radius 20, text white, size 16."}
    if asked["apply"] and node is None:
        return {"ok": False, "path": "skin", "say": "Select a widget first, so I know what to give the skin to."}
    if "wType" not in spec:
        spec["wType"] = WTYPE.get(node.type, "FlexContainer") if node and asked["apply"] else "FlexContainer"
    try:
        name, created = maker.create(spec)
    except ValueError as e:
        return {"ok": False, "path": "skin", "say": str(e)}
    say = f"{'Created' if created else 'Already have'} skin {name}."
    if asked["apply"]:
        result = session.edit([{"op": "set", "id": node.id, "attrs": {"skin": name}}], f"panel: set {node.id} skin={name}")
        if not result["ok"]:
            return {**result, "path": "skin", "skin": name, "skins_changed": True}
        say += f" {node.id} now uses it."
    if refresh:
        _refresh_canvas()    # also rewrites skins.css from the scratch project's theme
    return {"ok": True, "path": "skin", "say": say, "skin": name, "skins_changed": True, "ms": round((time.time() - t) * 1000)}


@app.post("/api/skin")
async def make_skin(req: Request):
    """Properties panel "New skin": a look -> a skin in the library and the canvas. The panel then applies it as an edit."""
    try:
        name, created = maker.create(await req.json())
    except ValueError as e:
        return {"ok": False, "say": str(e), **_state()}
    _refresh_canvas()
    return {"ok": True, "skin": name, "say": f"{'Created' if created else 'Already have'} skin {name}.", **_state()}


IMAGES = HOME / "work" / "images"   # images dropped on the app, kept so a script can be re-planned or checked later


def _form_words(name):
    """"frmTransferMoney" or "transfer money" -> "transfer money": the planner writes "new form called <words>"."""
    n = re.sub(r"^frm(?=[A-Z0-9])", "", name.strip())
    return " ".join(re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", n)).lower()


_last_image = {}


def _training(record):
    """Every image build: the image, the prompt the rules wrote and how it checked out. Data to train a model on when a GPU is
    available, so it can learn the same behaviour instead of having it described."""
    folder = DATA / "training"
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "image_agent.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **record}, ensure_ascii=False) + "\n")


def _unused_form_words(words):
    """A name whose form id is free, or one Saywright itself saved (Save may overwrite only those)."""
    existing = {p.stem for p in (PROJECT / "forms" / "desktop").glob("*.sm")} - _saved()
    n, out = 1, words
    while "frm" + "".join(w.capitalize() for w in out.split()) in existing:
        n += 1
        out = f"{words} {n}"
    return out


SLOTS = {"desktop": 1366, "tablet": 1024, "mobile": 640}     # the screenshot slots and the breakpoint width each one shows


def _agent(raw, filename, name, width, views_raw=None):
    """raw: the screenshot the form is built from. views_raw: {"tablet"|"mobile": bytes}, the same screen at a narrower
    size; those breakpoints then follow the screenshots instead of the rules."""
    if str(HERE / "vision") not in sys.path:
        sys.path.insert(0, str(HERE / "vision"))
    import agent           # imported on first use: OpenCV and the OCR models are only needed here
    from PIL import Image
    import io
    IMAGES.mkdir(parents=True, exist_ok=True)
    stem = f"{time.strftime('%Y%m%d-%H%M%S')}-{re.sub(r'[^A-Za-z0-9]', '', pathlib.Path(filename or '').stem)[:40] or 'image'}"
    path = IMAGES / f"{stem}.png"
    views = {}
    try:
        Image.open(io.BytesIO(raw)).convert("RGB").save(path)   # jpg/webp/RGBA -> one plain format for the reader
        for bp, data in (views_raw or {}).items():
            views[bp] = IMAGES / f"{stem}-{bp}.png"
            Image.open(io.BytesIO(data)).convert("RGB").save(views[bp])
    except OSError:
        return {"ok": False, "say": "One of the files is not an image I can open. Use PNG or JPG screenshots."}
    t = time.time()
    res = agent.run(str(path), name=_form_words(name) if name else None, filename=filename, width=width, project=PROJECT, library=DATA / "skins",
                    views={bp: str(p) for bp, p in views.items()})
    words = _form_words(res["form"]) if name else _unused_form_words(_form_words(res["form"]))
    lines = res["lines"]
    if words != res["form"]:        # the id was taken: the "new form" line is the only one that names the form
        lines = [f"new form called {words}" if l.startswith("new form called ") else l for l in lines]
    (IMAGES / f"{stem}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _last_image.update(path=str(path), width=res["width"], form="frm" + "".join(w.capitalize() for w in words.split()))
    _training({"event": "prompt", "image": path.name, "views": {bp: p.name for bp, p in views.items()}, "observed": res.get("observed"),
               "form": _last_image["form"], "width": res["width"], "mode": res["mode"], "size": res["size"], "prompt": lines})
    # a screenshot in the wrong slot: say so, it still builds as asked
    names = {1366: "desktop", 1024: "tablet", 640: "mobile"}
    looks = names.get(res.get("guessed"))
    warn = ""
    if width and looks and looks != names.get(width) and abs(res["guessed"] - width) > 400:
        warn = f"The {names.get(width)} screenshot looks like a {looks} screen. Check it is in the right slot."
    return {"ok": True, "lines": lines, "form": "frm" + "".join(w.capitalize() for w in words.split()), "width": res["width"], "mode": res["mode"],
            "size": res["size"], "kinds": res["kinds"], "seconds": round(time.time() - t, 1), "prompt_file": str(IMAGES / f"{stem}.txt"),
            "observed": res.get("observed") or {}, "warn": warn}


def _image_bytes(value):
    """A data URL or plain base64 -> bytes, or None."""
    import base64
    import binascii
    if not isinstance(value, str) or not value:
        return None
    try:
        return base64.b64decode(value.split(",", 1)[1] if value.startswith("data:") else value)
    except (binascii.Error, ValueError, IndexError):
        return None


@app.post("/api/agent")
async def image_agent(req: Request):
    """Image agent: a raw image body, nothing else needed (?filename= helps name the form; ?name= and ?width= override what
    it works out). -> the prompt. The UI shows it and runs it line by line through /api/command, like anything typed."""
    _build_cursor.clear()
    q = req.query_params
    name, filename = q.get("name", ""), q.get("filename", "")
    width = int(q["width"]) if q.get("width", "").isdigit() else None
    views = {}
    if req.headers.get("content-type", "").startswith("application/json"):
        # {"images": {"desktop"|"tablet"|"mobile": data URL}, "filename"?, "name"?}: any of the three. The widest one given
        # builds the form at its breakpoint; the narrower ones set their breakpoints.
        try:
            body = json.loads(await req.body())
        except ValueError:
            return {"ok": False, "say": "Send the screenshots as JSON."}
        images = body.get("images") if isinstance(body, dict) else None
        if not isinstance(images, dict) or not images or set(images) - set(SLOTS):
            return {"ok": False, "say": "Give at least one screenshot: desktop, tablet or mobile."}
        decoded = {slot: _image_bytes(images[slot]) for slot in SLOTS if slot in images}
        if any(not v or len(v) > 25_000_000 for v in decoded.values()):
            return {"ok": False, "say": "Each screenshot must be a PNG or JPG up to 25 MB."}
        name, filename = str(body.get("name") or name), str(body.get("filename") or filename)
        slots = list(decoded)
        width = SLOTS[slots[0]]
        raw = decoded[slots[0]]
        views = {slot: decoded[slot] for slot in slots[1:]}
    else:
        raw = await req.body()
        if not raw or len(raw) > 25_000_000:
            return {"ok": False, "say": "Send a PNG or JPG image up to 25 MB."}
    if name and not _form_words(name):
        return {"ok": False, "say": "Name the form, e.g. “transfer money”."}
    if width and width not in BREAKPOINTS.values():
        return {"ok": False, "say": f"Width must be one of {sorted(BREAKPOINTS.values())}."}
    try:
        return await run_in_threadpool(_agent, raw, filename, name, width, views)
    except Exception as e:   # a reader or planner failure: report it, never stop the backend
        return {"ok": False, "say": f"Could not read the image: {e}"}


# ---------- Figma: a frame's real layers instead of a screenshot ----------
FIGMA_CACHE = HOME / "work" / "figma"


def _figma():
    if str(HERE / "vision") not in sys.path:
        sys.path.insert(0, str(HERE / "vision"))
    import figma
    return figma


def _figma_link(key, node_id):
    return f"https://www.figma.com/design/{key}/f?node-id={node_id.replace(':', '-')}"


@app.get("/api/figma/status")
async def figma_status():
    figma = _figma()
    wait = figma.Client(FIGMA_CACHE).blocked()
    return {"ok": True, "token": figma.has_token(), "token_file": str(figma.TOKEN_FILE), "blocked_for": round(wait),
            "blocked_text": figma._duration(wait) if wait else ""}


@app.post("/api/figma/token")
async def figma_token(req: Request):
    """The person pastes their own token in the app; it is checked with Figma, then kept in ~/.saywright/figma_token.txt.
    Never logged, never sent anywhere but api.figma.com."""
    figma = _figma()
    body = await req.json()
    tok = str(body.get("token") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-]{20,200}", tok):
        return {"ok": False, "say": "That does not look like a Figma personal access token."}

    def check():
        r = urllib.request.Request("https://api.figma.com/v1/me", headers={"X-Figma-Token": tok})
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return json.load(resp).get("handle") or "you"
        except Exception:      # noqa: BLE001  (any failure means the token cannot be used)
            return None
    who = await run_in_threadpool(check)
    if not who:
        return {"ok": False, "say": "Figma did not accept that token."}
    figma.TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    figma.TOKEN_FILE.write_text(tok + "\n", encoding="utf-8")
    (FIGMA_CACHE / "_rate_limited.json").unlink(missing_ok=True)     # a pause belonged to the old token
    return {"ok": True, "say": f"Figma token saved. Signed in as {who}."}


@app.post("/api/figma/frames")
async def figma_frames(req: Request):
    """A Figma link -> the file's frames, and the frame for each breakpoint: the linked frame, and the same screen in the
    file's tablet and mobile sections."""
    figma = _figma()
    body = await req.json()

    def work():
        key, node_id = figma.parse_link(str(body.get("link") or ""))
        client = figma.Client(FIGMA_CACHE)
        frames = figma.catalogue(client, key, refresh=bool(body.get("refresh")))
        picked, linked = {}, None
        ids = {f["id"] for f in frames}
        if node_id in ids:
            linked = node_id
            picked = {bp: f["id"] for bp, f in figma.counterparts(frames, node_id).items()}
            guessed = [bp for bp, f in figma.counterparts(frames, node_id).items() if f.get("guess")]
        else:
            guessed = []
            if node_id:     # a section, a page or a layer inside a frame
                node = client.node(key, node_id, depth=2)
                inside = [f["id"] for f in figma.frames_in(node) if f["id"] in ids]
                if len(inside) == 1:
                    linked = inside[0]
                    picked = {bp: f["id"] for bp, f in figma.counterparts(frames, inside[0]).items()}
        if picked:          # the slots' thumbnails in one call, so the card does not spend one call each
            try:
                client.render(key, sorted(set(picked.values())), FIGMA_CACHE / "thumbs", scale=0.25)
            except figma.FigmaError:
                pass
        return {"ok": True, "key": key, "frames": frames, "picked": picked, "guessed": guessed, "linked": linked}
    try:
        return await run_in_threadpool(work)
    except figma.FigmaError as e:
        return {"ok": False, "say": str(e)}


@app.get("/api/figma/thumb")
async def figma_thumb(key: str, id: str):
    figma = _figma()
    if not re.fullmatch(r"[A-Za-z0-9]{10,}", key) or not re.fullmatch(r"[0-9]+[:\-][0-9]+(?:;[0-9:]+)*", id):
        return JSONResponse({"ok": False}, status_code=400)
    try:
        got = await run_in_threadpool(lambda: figma.Client(FIGMA_CACHE).render(key, [id.replace("-", ":")], FIGMA_CACHE / "thumbs", scale=0.25))
    except figma.FigmaError as e:
        return JSONResponse({"ok": False, "say": str(e)}, status_code=502)
    path = got.get(id.replace("-", ":"))
    return FileResponse(path) if path else JSONResponse({"ok": False}, status_code=404)


def _figma_build(links, name, sizes="shared"):
    """links: {"desktop"|"tablet"|"mobile": link to a frame}; the frames can come from different files.
    sizes: "shared" (one layout, the narrower frames set its breakpoints) or "exact" (a page per frame, figma.run_sizes)."""
    _build_cursor.clear()        # a new build starts from its own first line, not from the last build's place
    figma = _figma()
    t = time.time()
    build = figma.run_sizes if sizes == "exact" and len([v for v in links.values() if v]) > 1 else figma.run
    res = build(links, form=_form_words(name) if name else None, project=PROJECT, library=DATA / "skins", cache=FIGMA_CACHE)
    words = _form_words(res["form"]) if name else _unused_form_words(_form_words(res["form"]))
    lines = [f"new form called {words}" if l.startswith("new form called ") else l for l in res["lines"]]
    form = "frm" + "".join(w.capitalize() for w in words.split())
    IMAGES.mkdir(parents=True, exist_ok=True)
    (IMAGES / f"{time.strftime('%Y%m%d-%H%M%S')}-figma-{form}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    first = next(bp for bp in SLOTS if links.get(bp))
    _last_image.update(path=res["shot"], width=SLOTS[first], form=form)
    if first == "desktop":
        fit_frames = {}
        for slot, bp in (("tablet", "b2"), ("mobile", "b3")):
            if links.get(slot) and res["frames"].get(slot):
                fit_frames[bp] = [figma.parse_link(links[slot])[0], res["frames"][slot]["id"]]
        _remember_shot(form, res["shot"], res["size"], fit_frames, drawn=res.get("drawn", False), sizes=res.get("shots"))
    _training({"event": "prompt", "source": "figma", "frames": res["frames"], "observed": res.get("observed"), "form": form,
               "width": res["width"], "mode": "figma", "size": res["size"], "prompt": lines})
    return {"ok": True, "lines": lines, "form": form, "width": res["width"], "mode": "figma", "size": res["size"], "kinds": res["kinds"],
            "sizes": res.get("sizes", "shared"),
            "seconds": round(time.time() - t, 1), "observed": res.get("observed") or {}, "frames": res["frames"], "stages": res.get("stages") or {},
            "warn": f"{res['missing_images']} icons could not be exported from Figma, so they are empty boxes for now. {res['note']}" if res.get("missing_images") else ""}


@app.post("/api/figma/build")
async def figma_build(req: Request):
    """{"links": {"desktop"|"tablet"|"mobile": frame link}} (each size its own frame, from any file), or
    {"key", "frames": {size: frame id}} (one file) -> the prompt, like /api/agent."""
    figma = _figma()
    body = await req.json()
    links = {}
    if isinstance(body.get("links"), dict):
        for bp, link in body["links"].items():
            if bp not in SLOTS or not link:
                continue
            try:
                key, node = figma.parse_link(str(link))
            except figma.FigmaError as e:
                return {"ok": False, "say": f"{bp.title()}: {e}"}
            if not node:
                return {"ok": False, "say": f"The {bp} link has no frame in it. In Figma, right-click the frame > Copy link to selection."}
            links[bp] = _figma_link(key, node)
    else:
        key, frames = str(body.get("key") or ""), body.get("frames") or {}
        if not re.fullmatch(r"[A-Za-z0-9]{10,}", key) or not isinstance(frames, dict):
            return {"ok": False, "say": "Pick at least one Figma frame."}
        if any(not re.fullmatch(r"[0-9]+:[0-9]+(?:;[0-9:]+)*", str(v)) for v in frames.values() if v):
            return {"ok": False, "say": "Those are not Figma frame ids."}
        links = {bp: _figma_link(key, fid) for bp, fid in frames.items() if bp in SLOTS and fid}
    if not links:
        return {"ok": False, "say": "Give at least one Figma frame."}
    name = str(body.get("name") or "")
    try:
        return await run_in_threadpool(_figma_build, links, name, "exact" if body.get("sizes") == "exact" else "shared")
    except figma.FigmaError as e:
        return {"ok": False, "say": str(e)}
    except Exception as e:     # a converter failure: report it, never stop the backend
        return {"ok": False, "say": f"Could not build from Figma: {e}"}


# ---------- compare with Figma: the Desktop frame's picture, laid over the canvas behind a slider ----------
SHOTS_FILE = HOME / "work" / "figma_shots.json"     # form -> {"path", "size"}: kept across restarts


def _shots():
    try:
        return json.loads(SHOTS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _remember_shot(form, path, size, frames=None, drawn=False, sizes=None):
    shots = _shots()
    shots[form] = {"path": str(path), "size": size, "frames": frames or {}, "drawn": drawn,
                   "sizes": {bp: {**v, "path": str(v["path"])} for bp, v in (sizes or {}).items()}}
    SHOTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SHOTS_FILE.write_text(json.dumps(shots, indent=1), encoding="utf-8")


@app.get("/api/compare")
def compare_info(form: str = ""):
    """{ok, size} when the form was built from a Figma Desktop frame whose picture is on disk."""
    got = _shots().get(form or session.root.id)
    if not got or not pathlib.Path(got["path"]).exists():
        return {"ok": False}
    # drawn: Figma would not export the frame, so the picture is drawn from its layers (no icons unless exported before)
    # sizes: the tablet / mobile frames' pictures of a page-per-size build, compared at the frame's own width
    sizes = {bp: {"size": v["size"], "drawn": bool(v.get("drawn"))} for bp, v in (got.get("sizes") or {}).items()
             if bp != "desktop" and pathlib.Path(v["path"]).exists()}
    return {"ok": True, "form": form or session.root.id, "size": got["size"], "drawn": bool(got.get("drawn")), "sizes": sizes}


@app.get("/api/compare/image")
def compare_image(form: str, size: str = "desktop"):
    got = _shots().get(form)
    if got and size != "desktop":
        got = (got.get("sizes") or {}).get(size)
    if not got or not pathlib.Path(got["path"]).exists():
        return JSONResponse({"ok": False}, status_code=404)
    return FileResponse(got["path"], media_type="image/png")


def _pixel_match(image_path, render_path):
    """How alike the image and the render look, 0-100: both shrunk so small shifts do not count."""
    import cv2
    import numpy as np
    a, b = cv2.imread(image_path), cv2.imread(render_path)
    if a is None or b is None:
        return None
    b = cv2.resize(b, (a.shape[1], round(b.shape[0] * a.shape[1] / b.shape[1])))
    h = min(a.shape[0], b.shape[0])
    small = lambda m: cv2.resize(m[:h], (a.shape[1] // 8, h // 8), interpolation=cv2.INTER_AREA).astype(np.float32)  # noqa: E731
    return round(100 * (1 - float(np.abs(small(a) - small(b)).mean()) / 255))


def _fit_to_frames(form):
    """Figma builds: measure the form at the tablet and mobile frames' own widths and move what is off (vision/fit.py)."""
    frames_of = (_shots().get(form) or {}).get("frames") or {}
    if not frames_of or (HOME / "work" / "no_fit").exists():     # that file turns the fit off (for comparing)
        return None
    figma = _figma()
    import fit
    client = figma.Client(FIGMA_CACHE)
    frames = {}
    for bp, (key, fid) in frames_of.items():
        try:
            layers = figma.Layers(figma.frames_in(client.node(key, fid, False))[0])
        except Exception:      # noqa: BLE001  (a frame not in the cache: fit what we have)
            continue
        frames[bp] = (round(layers.W), fit.frame_items(layers))
        keys = getattr(_fit_to_frames, "keys", {})
        keys[bp] = (key, layers.frame if hasattr(layers, "frame") else figma.frames_in(client.node(key, fid, False))[0])
        _fit_to_frames.keys = keys
    if not frames:
        return None
    widths = ",".join([str(w) for w, _ in frames.values()] + (["360"] if "b3" in frames else []))
    report, changed = {}, 0

    def measure(only=None):
        return _boxes(form, only or widths)

    def offscreen(boxes, bp, w):
        """Widgets past the right edge at the frame width, and for mobile on a small phone too."""
        return sum(1 for ww in ([w, 360] if bp == "b3" else [w]) for b in boxes[str(ww)].values() if b.get("leaf") and b["box"][2] > ww + 1)

    # one breakpoint at a time, kept only when it measurably helps: closer to the frame, nothing pushed off screen
    for bp, (w, fr) in frames.items():
        mine = f"{w},360" if bp == "b3" else str(w)       # only this frame's width (and a small phone for mobile)
        boxes = measure(mine)
        if boxes is None:
            break
        before = fit.score(boxes[str(w)], fr)
        off0 = offscreen(boxes, bp, w)
        report[bp] = {"before": before}
        steps = 0
        if bp == "b3":
            bar = _phone_bar(fit, fr, *_fit_to_frames.keys.get(bp), client)
            if bar:
                report[bp]["bar"] = bar
                if bar.get("ok"):
                    steps += 1
                    _refresh_canvas()
                    boxes = measure(mine)
        last = before
        for attempt in range(5):
            # close enough already: each pass is a redraw and a measure, and five passes took a phone page from 2.2 to
            # 1.3 px. (Not "stop when a pass hardly helped": a first pass can overshoot, 6.8 -> 15.9 px, and the next
            # ones bring it to 1.5.)
            if last and last["mean"] <= 2.0 and last["worst"] <= 6:
                break
            ops, rep = fit.corrections(tree_index(session.root), session.root, boxes[str(w)], fr, bp, w, boxes.get("360") if bp == "b3" else None)
            report[bp]["last"] = rep
            if not ops:
                break
            result = session.edit(ops, f"panel: fitted to the Figma {'tablet' if bp == 'b2' else 'mobile'} frame ({len(ops)} values)")
            if result.get("ok") is False:
                report[bp]["error"] = result.get("say")
                break
            steps += 1
            _refresh_canvas()
            boxes = measure(mine)
            if boxes is None:
                break
            last = fit.score(boxes[str(w)], fr)
        after = fit.score(boxes[str(w)], fr) if boxes else None
        # kept only when it clearly lands: at least halves the distance (or ends within 8 px) and pushes nothing off screen
        worse = not after or not before or after["mean"] > max(8.0, before["mean"] * 0.5) or offscreen(boxes, bp, w) > off0
        if worse and steps:
            for _ in range(steps):
                session.undo()
            _refresh_canvas()
            report[bp]["kept"] = False
        else:
            report[bp]["kept"] = bool(steps)
            report[bp]["steps"] = steps
            changed += steps
        report[bp]["after"] = after
    report["changed"] = changed
    return report


def _hex(c):
    return "".join(f"{round(c[k] * 255):02x}" for k in "rgb") + f"{round(c.get('a', 1) * 255):02x}"


def _layer(n, wanted):
    if n.get("id") == wanted:
        return n
    for k in n.get("children", []):
        got = _layer(k, wanted)
        if got:
            return got
    return None


def _phone_bar(fit, frame, key, frame_raw, client):
    """The phone frame's own top bar (back, title, close) when the form has nothing like it: built hidden on desktop and
    tablet, shown on mobile, at the top of the page. Its buttons are exported from Figma once, then cached like the rest."""
    import hashlib
    idx = tree_index(session.root)
    if "flxPhoneBar" in idx or "flxPage" not in idx:
        return None
    known = set()
    for node, _p in idx.values():
        for k, v in node.attrs.items():
            if isinstance(v, str) and (k in ("text", "placeholder") or k.endswith(".text")):
                known.add(fit.norm(v))
    bar = fit.phone_bar(frame, known)
    if not bar:
        return None
    b = bar["box"]
    h = round(b[3] - b[1])
    ops = [{"op": "add", "type": "flex", "id": "flxPhoneBar", "parent": "flxPage", "after": None,
            "attrs": {"layout": "free", "w": "100%", "h": f"{h}dp", "top": "0dp", "left": "0dp", "visible": False, "b3.visible": True}}]
    for n, t in enumerate(bar["texts"]):
        look = t.get("look") or {}
        ink = "".join(f"{c:02x}" for c in (look.get("ink") or (11, 12, 36))) + "ff"
        skin, _new = maker.create(parse_skin(f"create a label skin with text {ink}, size {round(look.get('px') or 16)}{', bold' if look.get('bold') else ''}")["spec"])
        centred = abs((t["box"][0] + t["box"][2]) / 2 - (b[0] + b[2]) / 2) < 6
        attrs = {"text": t["text"], "skin": skin, "top": f"{round(t['box'][1] - b[1])}dp"}
        # centred: the bar's full width with the text centred in it (a preferred-width label with centerX came out
        # full width and left-aligned in Visualizer's runtime, under the back button)
        attrs.update({"w": "100%", "left": "0dp", "align": 5} if centred else {"w": "preferred", "left": f"{round(t['box'][0] - b[0])}dp"})
        ops.append({"op": "add", "type": "label", "id": f"lblPhoneBar{n + 1}", "parent": "flxPhoneBar", "attrs": attrs})
    images_dir = DATA / "images"
    names = {im["fid"]: f"fig{hashlib.sha1(f'{key}:{im['fid']}:box'.encode()).hexdigest()[:10]}.png" for im in bar["images"]}
    got, note = {}, ""
    if names:
        try:
            got = client.render(key, list(names), images_dir, scale=2, names=names, exact=True)
        except Exception as e:      # noqa: BLE001  (Figma's limit: the bar still gets its title)
            got = {i: images_dir / n for i, n in names.items() if (images_dir / n).exists()}
            note = str(e)[:160]
    # the icon beside a back link the form already has ("Back to home"): the phone bar's back button can use it
    back_src = None
    for node, parent in idx.values():
        if node.type == "label" and "back" in fit.norm(node.attrs.get("text")).split() and parent is not None:
            back_src = next((c.attrs.get("src") for c in parent.children if c.type == "image" and c.attrs.get("src")), None)
            if back_src:
                break
    for n, im in enumerate(bar["images"]):
        path = got.get(im["fid"])
        x0, y0, x1, y1 = im["box"]
        place = {"top": f"{round(y0 - b[1])}dp"}
        place.update({"left": f"{round(x0 - b[0])}dp"} if (x0 + x1) / 2 < (b[0] + b[2]) / 2 else {"right": f"{round(b[2] - x1)}dp"})
        raw = _layer(frame_raw, im["fid"]) if frame_raw else None
        if (not path or not (images_dir / pathlib.Path(path).name).exists()) and raw and (raw.get("fills") or raw.get("strokes")):
            # no picture from Figma right now: draw the button from its own layer (fill, border, corners)
            look = []
            fill = next((f for f in raw.get("fills") or [] if f.get("type") == "SOLID" and f.get("visible", True)), None)
            if fill:
                look.append(f"background {_hex(fill['color'])}")
            stroke = next((f for f in raw.get("strokes") or [] if f.get("type") == "SOLID"), None)
            if stroke:
                look.append(f"border {_hex(stroke['color'])}, border width {round(raw.get('strokeWeight') or 1)}")
            if raw.get("cornerRadius"):
                look.append(f"radius {round(raw['cornerRadius'])}")
            skin, _new = maker.create(parse_skin("create a flex skin with " + ", ".join(look))["spec"])
            bid = f"flxPhoneBarButton{n + 1}"
            ops.append({"op": "add", "type": "flex", "id": bid, "parent": "flxPhoneBar",
                        "attrs": {"layout": "free", "w": f"{round(x1 - x0)}dp", "h": f"{round(y1 - y0)}dp", "skin": skin, **place}})
            inner = (raw.get("children") or [None])[0]
            if back_src and "left" in place and inner and maker.copy_image(back_src):
                ib = inner.get("absoluteBoundingBox") or {}
                iw, ih = round(ib.get("width", 20)), round(ib.get("height", 20))
                ops.append({"op": "add", "type": "image", "id": f"imgPhoneBarBack{n + 1}", "parent": bid,
                            "attrs": {"src": back_src, "w": f"{iw}dp", "h": f"{ih}dp", "top": f"{round((y1 - y0 - ih) / 2)}dp", "left": f"{round((x1 - x0 - iw) / 2)}dp"}})
            continue
        if not path or not maker.copy_image(pathlib.Path(path).name):
            continue
        attrs = {"src": pathlib.Path(path).name, "w": f"{round(x1 - x0)}dp", "h": f"{round(y1 - y0)}dp", **place}
        ops.append({"op": "add", "type": "image", "id": f"imgPhoneBar{n + 1}", "parent": "flxPhoneBar", "attrs": attrs})
    result = session.edit(ops, "panel: the phone frame's own top bar, shown on mobile only")
    return {"ok": result.get("ok") is not False, "say": result.get("say"), "widgets": len(ops), "icons": len(got), "note": note}


# Visualizer's breakpoints (b1 up to 1366, b2 up to 1024, b3 up to 640): the narrowest and widest width of each
BP_RANGE = {"b1": (1025, 1366), "b2": (641, 1024), "b3": (360, 640)}


def _visualizer_heights(form):
    """A flex that is a fixed height on desktop but "preferred" on tablet or mobile needs autogrow, and autogrow is one
    setting for all breakpoints. Visualizer drops it when it saves a form whose desktop height is fixed (seen 27 Nov:
    every such row came out 220dp tall in Live Preview and the next section ran over it). So none are left:
      - desktop content already fills the fixed height: the desktop height becomes preferred too (nothing moves there);
      - hidden on that breakpoint: the override goes;
      - otherwise: the breakpoint gets a fixed height, the tallest the content needs across that breakpoint's widths."""
    idx = tree_index(session.root)
    cands = []
    for wid, (n, _p) in idx.items():
        h = str(n.attrs.get("h") or "")
        bps = [k.split(".")[0] for k, v in n.attrs.items() if k.endswith(".h") and k.count(".") == 1 and v == "preferred"]
        if n.type in ("flex", "scrollflex") and re.fullmatch(r"\d+(\.\d+)?dp", h) and bps:
            cands.append((n, bps))
    if not cands:
        return []
    widths = sorted({1366} | {w for n, bps in cands for bp in bps for w in BP_RANGE.get(bp, ())})
    boxes = _boxes(form, ",".join(map(str, widths)))
    if boxes is None:
        return []
    ops, said = [], []

    def content(n, w):
        shown = boxes[str(w)]
        if n.id not in shown:
            return None
        kids = [shown[c.id]["box"][3] for c in n.children if c.id in shown]
        return max(kids) - shown[n.id]["box"][1] if kids else 0

    for n, bps in cands:
        fixed = float(n.attrs["h"][:-2])
        desk = content(n, 1366)
        if desk is not None and abs(desk - fixed) <= 1.5:
            ops.append({"op": "set", "id": n.id, "attrs": {"h": "preferred"}})
            said.append(f"{n.id}: preferred on desktop too")
            continue
        for bp in bps:
            if n.attrs.get(f"{bp}.visible") is False:
                ops.append({"op": "set", "id": n.id, "attrs": {f"{bp}.h": None}})
                said.append(f"{n.id}: hidden on {bp}, no height there")
                continue
            need = [c for c in (content(n, w) for w in BP_RANGE[bp]) if c is not None]
            if need:
                ops.append({"op": "set", "id": n.id, "attrs": {f"{bp}.h": f"{round(max(need))}dp"}})
                said.append(f"{n.id}: {bp} {round(max(need))}dp")
    if ops:
        result = session.edit(ops, f"panel: heights Visualizer keeps ({len(ops)})")
        if result.get("ok") is False:
            return [f"not changed: {result.get('say')}"]
        _refresh_canvas()
    return said


def _quality():
    form = session.root.id
    fitted = None
    t_check = time.time()       # stage timings for the agent flow panel
    out = HOME / "work" / "checks"
    prefix = {"1366": "", "1024": "b2.", "640": "b3.", "360": "b3."}
    grown = 0
    for attempt in range(4):       # look, grow any panel something spills out of, look again
        res = _check(form, out)
        if res is None:
            return {"ok": False, "say": "The quality check could not run."}
        widths = res["widths"]
        ops = {}
        known = tree_index(session.root)
        for w, r in widths.items():
            for spill in r["spills"]:
                if spill["panel"] in known:
                    key = (spill["panel"], prefix[w] + "h")
                    ops[key] = max(ops.get(key, 0), spill["height"] + spill["by"] + 12)
        # cards side by side at one height stay at one height: a grown card takes its row's same-height neighbours along
        for (wid, key), h in list(ops.items()):
            node, parent = known[wid]
            # side by side only: rows stacked one under another are not cards in a row (one wrapped address had grown
            # every row of a summary card, 16 px each)
            bpk = key[:-1]       # "" | "b2." | "b3."
            if not parent or (parent.attrs.get(bpk + "layout") or parent.attrs.get("layout")) != "horizontal":
                continue
            for sib in (parent.children if parent else []):
                if sib.id != wid and sib.attrs.get(key) == node.attrs.get(key) and node.attrs.get(key):
                    ops[(sib.id, key)] = max(ops.get((sib.id, key), 0), h)
        if not ops or attempt == 3:
            break
        session.edit([{"op": "set", "id": wid, "attrs": {key: f"{h}dp"}} for (wid, key), h in ops.items()], f"panel: image agent grew {len(ops)} panels so nothing spills")
        _refresh_canvas()
        grown += len(ops)
    t_fit = time.time()
    try:
        fitted = _fit_to_frames(form)
    except Exception as e:      # noqa: BLE001  (the fit is an extra: the check still runs)
        fitted = {"error": f"{type(e).__name__}: {e}"}
    if fitted and fitted.get("changed"):     # look again at the fitted form, so the report is about what is there now
        res = _check(form, out)
        if res is not None:
            problems = lambda ws: sum(len(r["clipped"]) + len(r["overlaps"]) + len(r["offscreen"]) + len(r["spills"]) + len(r.get("covered", [])) + (1 if r["overflow"] else 0) for r in ws.values())  # noqa: E731
            again = res["widths"]
            if problems(again) > problems(widths):
                # closer to the frames but broken somewhere they do not show: undo the fit of the breakpoint whose widths
                # got worse (and any fitted after it: undo is a stack), keep the other (one bad phone value had thrown
                # away a good tablet fit too)
                widths_of = {"b2": {"1024"}, "b3": {"640", "360"}}
                worse = {bp for bp, ws in widths_of.items() if problems({w: r for w, r in again.items() if w in ws}) > problems({w: r for w, r in widths.items() if w in ws})}
                applied = [bp for bp in fitted if bp in widths_of and isinstance(fitted[bp], dict) and fitted[bp].get("kept")]
                if not worse or problems({w: r for w, r in again.items() if w not in set().union(*widths_of.values())}) > problems({w: r for w, r in widths.items() if w not in set().union(*widths_of.values())}):
                    worse = set(applied)        # worse on desktop (or no telling): all of it goes
                undo = []
                for bp in reversed(applied):
                    if worse <= set(undo):
                        break
                    undo.append(bp)
                said, res = [], None
                for i, bp in enumerate(undo):
                    steps = fitted[bp].get("steps", 0)
                    if len(undo) == 1:
                        # one breakpoint: step back a pass at a time (newest first) and keep the passes that were fine; a
                        # check is ~2 s now that Chrome stays open
                        taken = 0
                        while taken < steps:
                            session.undo()
                            taken += 1
                            _refresh_canvas()
                            res = _check(form, out)
                            if res is None or problems(res["widths"]) <= problems(widths):
                                break
                    else:
                        for _ in range(steps):
                            session.undo()
                        taken = steps
                    fitted["changed"] -= taken
                    fitted[bp]["steps"] = steps - taken
                    fitted[bp]["kept"] = steps - taken > 0
                    said.append(f"{bp} {taken} of {steps} passes")
                if res is None or len(undo) > 1:
                    _refresh_canvas()
                    res = _check(form, out)
                fitted["undone"] = f"{problems(again)} problems after the fit against {problems(widths)} before: undid {', '.join(said)}"
                # what the fit broke, so the next fix can aim at it
                fitted["undone_why"] = {w: {k: v for k, v in r.items() if isinstance(v, list) and v and k != "visible"}
                                        for w, r in again.items() if w in set().union(*(widths_of[b] for b in undo if b in widths_of))}
                if res is not None and fitted["changed"]:
                    widths = res["widths"]
            else:
                widths = again
    # last: heights Visualizer keeps when it saves the form (it drops autogrow from fixed-height desktop flexes)
    t_heights = time.time()
    try:
        heights = _visualizer_heights(form)
    except Exception as e:      # noqa: BLE001
        heights = [f"{type(e).__name__}: {e}"]
    if heights:
        fitted = {**(fitted or {}), "heights": heights}
        res = _check(form, out)
        if res is not None:
            widths = res["widths"]
    t_final = time.time()
    report = {"ok": True, "form": form, "widths": {}, "grown": grown, "fitted": fitted,
              "timings": {"check": round((t_fit - t_check) * 1000), "fit": round((t_heights - t_fit) * 1000),
                          "heights": round((t_final - t_heights) * 1000)}}
    names = {"1366": "Desktop", "1024": "Tablet", "640": "Mobile", "360": "Phone (360)"}
    for w, r in widths.items():
        covered = r.get("covered", [])
        problems = len(r["clipped"]) + len(r["overlaps"]) + len(r["offscreen"]) + len(r["spills"]) + len(covered) + (1 if r["overflow"] else 0)
        report["widths"][w] = {"name": names[w], "problems": problems, "clipped": r["clipped"], "overlaps": r["overlaps"], "offscreen": r["offscreen"],
                               "spills": r["spills"], "covered": covered, "overflow": r["overflow"], "height": r["height"]}
    # what Visualizer's own runtime does that the canvas does not (vizlint.py): from the form's generated JSON
    if str(HERE / "vision") not in sys.path:
        sys.path.insert(0, str(HERE / "vision"))
    import vizlint
    report["visualizer"] = vizlint.lint(CANVAS_PROJECT / "forms" / "desktop" / f"{form}.sm")
    if _last_image.get("form") == form:
        w = str(_last_image["width"])
        report["match"] = _pixel_match(_last_image["path"], str(out / f"{form}-{w}.png"))
        report["match_width"] = names.get(w)
    _training({"event": "check", "form": form, "report": {k: v for k, v in report.items() if k != "ok"}})
    return report


@app.post("/api/agent/check")
async def agent_check():
    """Render the form at each breakpoint and report clipped text, overlaps and anything off the screen."""
    try:
        return await run_in_threadpool(_quality)
    except (subprocess.TimeoutExpired, ValueError, KeyError, OSError) as e:
        return {"ok": False, "say": f"The quality check could not run: {e}"}


def _review():
    if str(HERE / "vision") not in sys.path:
        sys.path.insert(0, str(HERE / "vision"))
    import review
    found = tree_index(session.root)
    texts = [(wid, key, node.attrs[key]) for wid, (node, _p) in found.items() for key in ("text", "placeholder") if isinstance(node.attrs.get(key), str)]
    res = review.review([t for _, _, t in texts])
    ops = [{"op": "set", "id": wid, "attrs": {key: res["changes"][t]}} for wid, key, t in texts if t in res["changes"]]
    if ops:
        session.edit(ops, f"panel: model text review, {len(ops)} changes")
        _refresh_canvas()
    return res, ops


@app.post("/api/agent/review")
async def agent_review():
    """The local model reads the form's text for OCR mistakes. Each accepted change is one undoable edit."""
    res, ops = await run_in_threadpool(_review)
    return {"ok": not res["error"], "say": res["error"] or (f"{len(ops)} text fixes from the model." if ops else "The model found nothing to fix."), "fixed": len(ops),
            "seconds": res["seconds"], "changes": [{"from": a, "to": b} for a, b in res["changes"].items()], **_state()}


DELETE_FORM = re.compile(r"^(?:please\s+)?(?:delete|remove)\s+(?:(?:this|the|current|my)\s+)*form(?:\s+(?:called|named))?(?:\s+([A-Za-z][\w ]*))?[.!]?$", re.I)


def _form_paths(form_id, project=None):
    project = project or PROJECT
    return {"form": project / "forms" / "desktop" / f"{form_id}.sm", "controller": project / "controllers" / "desktop" / f"{form_id}Controller"}


def _references(form_id):
    """Other files in the project that name this form: deleting it would leave them pointing at nothing."""
    own = {p.resolve() for p in _form_paths(form_id).values()}
    found = []
    pattern = re.compile(rf"\b{re.escape(form_id)}\b")
    for folder, suffixes in (("controllers", (".js",)), ("modules", (".js",)), ("forms", (".json",)), ("templates", (".json",)), ("navigation", (".json",))):
        for f in (PROJECT / folder).rglob("*") if (PROJECT / folder).exists() else []:
            if f.suffix not in suffixes or not f.is_file() or any(o in f.resolve().parents for o in own):
                continue
            try:
                if pattern.search(f.read_text(encoding="utf-8", errors="ignore")):
                    found.append(f.relative_to(PROJECT).as_posix())
            except OSError:
                continue
    props = PROJECT / "projectProperties.json"
    if props.exists() and pattern.search(props.read_text(encoding="utf-8", errors="ignore")):
        found.append("projectProperties.json")
    return found


def _trash_list():
    if not TRASH.exists():
        return []
    items = []
    for p in sorted(TRASH.iterdir(), reverse=True):
        if p.is_dir() and "__" in p.name:
            stamp, form = p.name.split("__", 1)
            items.append({"trash": p.name, "form": form, "deleted": stamp})
    return items


@app.get("/api/forms")
def forms_list(id: str = ""):
    """What the Delete form dialog shows. With ?id= it also lists what else in the project names that form."""
    current = session.root.id
    saved = sorted(_saved())
    return {"current": current, "current_saved": current in saved, "saved": saved, "trash": _trash_list(),
            "references": _references(id) if id in saved else []}


@app.post("/api/forms/delete")
async def forms_delete(req: Request):
    """A form Saywright made -> the trash, where it can be restored. Forms that came with the project are refused."""
    form_id = (await req.json()).get("id", "")
    current = form_id == session.root.id
    saved = _saved()
    if form_id not in saved:
        if current:     # never saved, so nothing is on disk: this just starts again
            session.start("frmNewForm")
            _refresh_canvas()
            return {"ok": True, "say": f"Discarded {form_id}: it was never saved.", "current_deleted": True, **_state()}
        exists = _form_paths(form_id)["form"].exists() if form_id.isidentifier() else False
        return {"ok": False, "say": f"{form_id} came with {PROJECT.name}, so Saywright won't delete it. Delete it in Visualizer if you mean to." if exists
                else f"There is no saved form called {form_id}.", **_state()}
    slot = TRASH / f"{time.strftime('%Y%m%d-%H%M%S')}__{form_id}"
    slot.mkdir(parents=True, exist_ok=True)
    moved = []
    try:
        for key, path in _form_paths(form_id).items():
            if path.exists():
                shutil.move(str(path), str(slot / path.name))
                moved.append((path, slot / path.name))
    except OSError as e:     # e.g. Visualizer holding a file open: put back what moved, so the form is not left half deleted
        for original, kept in moved:
            shutil.move(str(kept), str(original))
        slot.rmdir()
        return {"ok": False, "say": f"Could not delete {form_id}: {e}. If it is open in Visualizer, close it there and try again.", **_state()}
    spec = _specs_dir() / f"{form_id}.spec"
    if spec.exists():
        shutil.move(str(spec), str(slot / spec.name))
    for path in _form_paths(form_id, CANVAS_PROJECT).values():    # the scratch copy, or the canvas would keep rendering it
        if path.exists():
            shutil.rmtree(path)
    for f in CACHE_FILES:     # Visualizer rebuilds its caches; stale ones point at the deleted form
        (PROJECT / f).unlink(missing_ok=True)
    _saved_file().write_text(json.dumps(sorted(saved - {form_id})), encoding="utf-8")
    if current:
        session.start("frmNewForm")
        _refresh_canvas()
    return {"ok": True, "say": f"Deleted {form_id}. It is in the trash: you can restore it from Delete form.", "current_deleted": current, "deleted": form_id, **_state()}


@app.post("/api/forms/restore")
async def forms_restore(req: Request):
    """Put a deleted form back. Refused if a form of that name exists again."""
    name = (await req.json()).get("trash", "")
    item = next((i for i in _trash_list() if i["trash"] == name), None)     # only names from the listing: no paths from outside
    if not item:
        return {"ok": False, "say": "That form is no longer in the trash.", **_state()}
    form_id = item["form"]
    paths = _form_paths(form_id)
    if paths["form"].exists():
        return {"ok": False, "say": f"A form called {form_id} exists again, so I won't overwrite it. Rename or delete that one first.", **_state()}
    slot = TRASH / name
    try:
        for path in paths.values():
            kept = slot / path.name
            if kept.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(kept), str(path))
        spec = slot / f"{form_id}.spec"
        if spec.exists():
            (_specs_dir()).mkdir(parents=True, exist_ok=True)
            shutil.move(str(spec), str(_specs_dir() / spec.name))
        slot.rmdir()
    except OSError as e:
        return {"ok": False, "say": f"Could not restore {form_id}: {e}", **_state()}
    for f in CACHE_FILES:
        (PROJECT / f).unlink(missing_ok=True)
    _saved_file().write_text(json.dumps(sorted(_saved() | {form_id})), encoding="utf-8")
    return {"ok": True, "say": f"Restored {form_id}. Open it from Open saved.", "restored": form_id, **_state()}


@app.post("/api/reveal")
async def reveal(req: Request):
    """Open a folder in Explorer. Only folders under the project or Saywright's own exports."""
    target = pathlib.Path((await req.json()).get("path", "")).resolve()
    allowed = [PROJECT.resolve(), EXPORTS.resolve(), *(pathlib.Path(w).resolve() for w in _registry()["workspaces"])]
    if not any(target == a or a in target.parents for a in allowed) or not target.exists():
        return {"ok": False, "say": "Not a Saywright folder."}
    os.startfile(target if target.is_dir() else target.parent)  # noqa: S606 (Windows, local only)
    return {"ok": True}


# ---------- workspaces and projects: list, add, create, open, preview ----------
PROJECT_NAME = re.compile(r"[A-Za-z][A-Za-z0-9]{2,39}")
# never copied into a new project: Visualizer's build output and caches, the base's own docs and its storyboard
# (which names the base's forms by kuid)
NEW_PROJECT_SKIP = {".webapps", ".backup", ".exports", ".git", ".storyboard", "README.md", *CACHE_FILES}
NAME_KEYS = ("appidkey", "appnamekey", "apppackagekey", "andwearapppackagekey", "iphonebundleidentifierkey", "winmangotiletitlekey")
PREVIEW = HOME / "work" / "preview"
PREVIEW.mkdir(parents=True, exist_ok=True)
app.mount("/preview", StaticFiles(directory=PREVIEW, html=True), name="preview")


def _forms_in(p):
    return sorted(f.stem for f in (pathlib.Path(p) / "forms" / "desktop").glob("*.sm") if f.is_dir())


def _saved_in(p):
    f = _saved_file(p)
    try:
        return set(json.loads(f.read_text(encoding="utf-8"))) if f.exists() else set()
    except ValueError:
        return set()


def _project_card(p):
    p = pathlib.Path(p)
    try:
        props = json.loads((p / "projectProperties.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        props = {}
    theme = p / "themes" / (props.get("defaulttheme") or "defaultTheme")
    forms = _forms_in(p)
    stamps = [f.stat().st_mtime for f in [p / "projectProperties.json", *((p / "forms" / "desktop") / f"{x}.sm" for x in forms)] if f.exists()]
    info = _project_info(p)
    return {"name": p.name, "path": str(p), "forms": len(forms), "saywright_forms": len(_saved_in(p) & set(forms)),
            "components": len([d for d in (p / "userwidgets").iterdir() if d.is_dir()]) if (p / "userwidgets").is_dir() else 0,
            "skins": len(list(theme.glob("*.json"))) if theme.is_dir() else 0,
            "modified": time.strftime("%d %b %Y %H:%M", time.localtime(max(stamps))) if stamps else "",
            "viz_version": props.get("vizDisplayVersion") or "", "current": _same(p, PROJECT),
            "base": pathlib.Path(info["base"]).name if info.get("base") else "", "created_here": bool(info.get("base"))}


def _workspaces():
    reg = _registry()
    out = []
    for w in reg["workspaces"]:
        wp = pathlib.Path(w)
        projects = [_project_card(d) for d in sorted(wp.iterdir(), key=lambda d: d.name.lower()) if d.is_dir() and _complete(d)] if wp.is_dir() else []
        out.append({"path": str(wp), "name": wp.name, "exists": wp.is_dir(), "projects": projects,
                    "current": any(_same(PROJECT.parent, wp) for _ in [0])})
    return {"workspaces": out, "project": str(PROJECT), "project_name": PROJECT.name, "workspace": str(PROJECT.parent),
            "form": session.root.id}


@app.get("/api/workspaces")
def workspaces():
    return _workspaces()


@app.post("/api/workspaces/add")
async def workspace_add(req: Request):
    """A folder that holds (or will hold) Visualizer projects. create: make the folder if it is not there."""
    body = await req.json()
    raw = (body.get("path") or "").strip().strip('"')
    if not raw:
        return {"ok": False, "say": "Give the folder of the workspace."}
    wp = pathlib.Path(raw).expanduser()
    if not wp.is_absolute():
        return {"ok": False, "say": "Give the full path, e.g. C:\\Users\\you\\VisualizerWorkspace."}
    if _complete(wp):
        return {"ok": False, "say": f"{wp.name} is a project, not a workspace. Add the folder it is in: {wp.parent}"}
    if not wp.is_dir():
        if not body.get("create"):
            return {"ok": False, "say": f"There is no folder {wp}. Tick 'create it' to make a new workspace there."}
        wp.mkdir(parents=True)
    reg = _registry()
    if not any(_same(w, wp) for w in reg["workspaces"]):
        reg["workspaces"].append(str(wp))
        _write_registry(reg)
    found = sum(1 for d in wp.iterdir() if d.is_dir() and _complete(d))
    return {"ok": True, "say": f"Added workspace {wp.name} ({found} project{'s' if found != 1 else ''}).", **_workspaces()}


@app.post("/api/workspaces/remove")
async def workspace_remove(req: Request):
    """Takes a workspace off Saywright's list. Nothing on disk is touched."""
    wp = (await req.json()).get("path") or ""
    if _same(wp, DEFAULT_PROJECT.parent):
        return {"ok": False, "say": "That is Saywright's own workspace; it stays on the list."}
    if _same(wp, PROJECT.parent):
        return {"ok": False, "say": "The open project is in that workspace. Open a project elsewhere first."}
    reg = _registry()
    reg["workspaces"] = [w for w in reg["workspaces"] if not _same(w, wp)]
    _write_registry(reg)
    return {"ok": True, "say": "Removed from the list. The folder and its projects are untouched.", **_workspaces()}


def _create_project(workspace, name, base):
    """A new Visualizer project in the workspace, made from a base project: its theme and skins, images, fonts,
    components, segment templates and shared modules come along; its forms (and their controllers) do not."""
    wp, base = pathlib.Path(workspace), pathlib.Path(base)
    if not PROJECT_NAME.fullmatch(name or ""):
        raise ValueError("A project name is 3 to 40 letters and digits, starting with a letter (Visualizer's rule).")
    if not wp.is_dir():
        raise ValueError(f"There is no workspace folder {wp}.")
    if not _complete(base):
        raise ValueError(f"{base} is not a complete Visualizer project to start from.")
    target = wp / name
    if target.exists() or any(d.name.lower() == name.lower() for d in wp.iterdir()):
        raise ValueError(f"{wp.name} already has a {name}. Pick another name.")
    forms = {f.stem for f in (base / "forms").glob("*/*.sm")}

    def skip(folder, names):
        rel = pathlib.Path(folder).relative_to(base).parts
        out = set(names) & set(CACHE_FILES)
        if not rel:
            out |= set(names) & NEW_PROJECT_SKIP
        elif len(rel) == 2 and rel[0] == "forms":
            out |= set(names)                                   # forms/<channel>/: empty
        elif len(rel) == 2 and rel[0] == "controllers":
            out |= {n for n in names if n.endswith("Controller") and n[:-len("Controller")] in forms}   # template controllers stay
        return out

    shutil.copytree(base, target, ignore=skip)
    props_path = target / "projectProperties.json"
    props = json.loads(props_path.read_text(encoding="utf-8-sig"))
    for k in NAME_KEYS:
        if isinstance(props.get(k), str):
            props[k] = props[k].replace(base.name, name)
    props["desktopstartupformkey"] = ""     # it named one of the base's forms
    props["startupformkey"] = ""
    write_json(props_path, props)
    headless = target / "HeadlessBuild.properties"
    if headless.exists():
        headless.write_text(headless.read_text(encoding="utf-8").replace(base.name, name), encoding="utf-8")
    (_project_home(target) / "project.json").write_text(json.dumps(
        {"base": str(base), "created": time.strftime("%Y-%m-%d %H:%M"), "by": "Saywright"}, indent=1), encoding="utf-8")
    return target


@app.post("/api/projects/create")
async def project_create(req: Request):
    body = await req.json()
    t = time.time()
    try:
        target = _create_project(body.get("workspace") or str(PROJECT.parent), (body.get("name") or "").strip(),
                                 body.get("base") or str(PROJECT))
    except (ValueError, OSError) as e:
        return {"ok": False, "say": str(e), **_workspaces()}
    say = f"Created {target.name} in {target.parent.name} from {pathlib.Path(body.get('base') or PROJECT).name} ({time.time() - t:.1f} s)."
    if body.get("open", True):
        opened = _open_project(target)
        return {**opened, "say": say + " " + opened["say"]}
    return {"ok": True, "say": say, **_workspaces()}


def _open_project(path):
    try:
        _load_project(path)
    except ValueError as e:
        return {"ok": False, "say": str(e), **_workspaces()}
    _build_cursor.clear()
    _last_image.clear()
    canvas.update(form=None)
    try:
        _repair_saved_forms()
    except Exception as e:      # noqa: BLE001
        print(f"Could not check saved forms: {e}", flush=True)
    _refresh_canvas()
    return {"ok": True, "say": f"Opened {PROJECT.name}; you are on {session.root.id}.", **_workspaces(), "state": _state()}


@app.post("/api/projects/open")
async def project_open(req: Request):
    body = await req.json()
    opened = _open_project(body.get("path") or "")
    form = body.get("form")
    if opened["ok"] and form and form != session.root.id:
        if form in _saved() and (_specs_dir() / f"{form}.spec").exists():
            session.load_spec((_specs_dir() / f"{form}.spec").read_text(encoding="utf-8"))
            _refresh_canvas()
            opened.update(say=f"Opened {form} in {PROJECT.name}.", state=_state())
    return opened


@app.get("/api/projects/forms")
def project_forms(path: str):
    p = pathlib.Path(path)
    if not _complete(p):
        return {"ok": False, "say": "Not a Visualizer project."}
    saved = _saved_in(p)
    current = _same(p, PROJECT)
    out = []
    for f in _forms_in(p):
        folder = p / "forms" / "desktop" / f"{f}.sm"
        out.append({"id": f, "saywright": f in saved, "widgets": sum(1 for _ in folder.glob("*.json")) - 1,
                    "modified": time.strftime("%d %b %H:%M", time.localtime(folder.stat().st_mtime)),
                    "open": current and f == session.root.id})
    unsaved = current and session.root.id not in {x["id"] for x in out}
    return {"ok": True, "project": _project_card(p), "forms": out,
            "unsaved": {"id": session.root.id, "widgets": len(tree_index(session.root)) - 1} if unsaved else None}


@app.post("/api/projects/preview")
async def project_preview(req: Request):
    """Any form of any listed project, rendered by viz2react into its own folder (read only)."""
    body = await req.json()
    p, form = pathlib.Path(body.get("path") or ""), body.get("form") or ""
    if not _complete(p) or form not in _forms_in(p):
        return {"ok": False, "say": "No such form in that project."}
    key = f"{p.name}-{hashlib.sha1(str(p.resolve()).lower().encode()).hexdigest()[:8]}"
    t = time.time()
    reply = renderer.render(p, PREVIEW / key, [form])
    if not reply.get("ok"):
        return {"ok": False, "say": f"Could not draw {form}: {str(reply.get('error', ''))[:200]}"}
    return {"ok": True, "url": f"/preview/{key}/index.html#/{form}", "ms": round((time.time() - t) * 1000)}


# ---------- Figma Auto Layout, one to one (vision/autolayout.py; trial 2026-12-02) ----------
def _figma_autolayout(links, name):
    figma = _figma()
    import autolayout
    import agent
    from drawframe import draw
    _build_cursor.clear()
    t0 = time.time()
    client = figma.Client(FIGMA_CACHE)
    frames, key = [], None
    for size in ("desktop", "tablet", "mobile"):
        if not links.get(size):
            continue
        k, node = figma.parse_link(links[size])
        found = figma.frames_in(client.node(k, node, False))
        if not found:
            return {"ok": False, "say": f"The {size} link is not a frame."}
        frames.append((size, found[0]))
        key = key or k
    if not frames:
        return {"ok": False, "say": "Give at least one Figma frame."}
    t_read = time.time()
    images_dir = DATA / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    # a dry pass to know which layers are pictures, one Figma export call for those not on disk yet, then the build
    decisions = _region_decisions()
    _root, dry = autolayout.build(frames, key, lambda wt, look: "x", set(), "frmDry", decisions=decisions)
    want = {nid: nm for nid, nm in dry["icons"].items() if not (images_dir / nm).exists()}
    # complex regions shown as a picture: an illustration is Figma's own picture of it (exact, in the same export call);
    # a background is the decoration alone, drawn here from its layers (Figma cannot export a frame without its content)
    pictures = {}
    for reg in dry["regions"]:
        if reg["decision"] != "image":
            continue
        nm = f"fig{hashlib.sha1(f'{key}:{reg['id']}:{reg['kind']}:region'.encode()).hexdigest()[:10]}.png"
        pictures[reg["id"]] = nm
        if reg["kind"] == "illustration" and not (images_dir / nm).exists():
            want[reg["id"]] = nm
    note = ""
    if want:
        try:
            client.render(key, sorted(want), images_dir, scale=2, names=want, exact=True)
        except figma.FigmaError as e:
            note = str(e)
    # what Figma did not give is drawn from its layers, under its own name: Figma's exact picture replaces a drawn
    # illustration on a later build, once Figma answers again
    drawn_names = set()
    for reg in dry["regions"]:
        nm = pictures.get(reg["id"])
        if nm and reg["kind"] == "illustration" and not (images_dir / nm).exists():
            nm = pictures[reg["id"]] = nm[:-4] + "d.png"
        if nm and (reg["kind"] == "background" or nm.endswith("d.png")):
            drawn_names.add(nm)
    _draw_regions(frames, dry["regions"], pictures, dry["icons"], images_dir)
    images = {f.name for f in images_dir.glob("fig*.png")}
    pictures = {nid: nm for nid, nm in pictures.items() if (images_dir / nm).exists()}
    fonts = _project_fonts()
    words = _form_words(name) if name else _unused_form_words(_form_words(agent.form_name(figma.screen_name(frames[0][1].get("name", "")), [])))
    form = "frm" + "".join(w.capitalize() for w in words.split())
    created = []

    def skin(wtype, look):
        nm, new = maker.create({"wType": wtype, **look})
        if new:
            created.append(nm)
        return nm

    root, rep = autolayout.build(frames, key, skin, images, form, fonts, pictures, decisions)
    for nm in rep["icons"].values():
        if nm in images:
            maker.copy_image(nm)
    for reg in rep["regions"]:
        if reg.get("picture"):
            maker.copy_image(reg["picture"])
        reg["drawn"] = reg.get("picture") in drawn_names
    if fonts:
        _install_fonts(CANVAS_PROJECT)
    errors = session._errors(root)
    if errors:
        return {"ok": False, "say": "The converted form did not pass the checks: " + "; ".join(errors[:3])}
    session.start(form, root)
    session._log({"event": "start", "spec": format_spec(root), "source": "figma-autolayout", "frames": {s: f["id"] for s, f in frames}})
    _refresh_canvas()
    # the frames' pictures, for Compare with Figma (desktop, and each size); no fit: the layout is the design's own
    shots = {}
    for size, frame in frames:
        shot = FIGMA_CACHE / "frames" / f"fig{hashlib.sha1(f'{key}:{frame['id']}:1'.encode()).hexdigest()[:10]}.png"
        drawn = False
        if not shot.exists():
            sketch = shot.with_name(shot.stem + "-drawn.png")
            if not sketch.exists():
                try:
                    draw(frame, {}, sketch)
                except Exception:      # noqa: BLE001  (no picture: Compare is left out for that size)
                    continue
            shot, drawn = sketch, True
        cut = rep["sizes"][size].get("cut") or 0
        if cut:
            from PIL import Image
            app_shot = shot.with_name(shot.stem + "-app.png")
            im = Image.open(shot)
            im.crop((0, round(cut), im.width, im.height)).save(app_shot)
            shot = app_shot
        b = frame["absoluteBoundingBox"]
        shots[size] = {"path": str(shot), "size": [round(b["width"]), round(b["height"] - cut)], "drawn": drawn}
    first = frames[0][0]
    if first == "desktop" and "desktop" in shots:
        _remember_shot(form, shots["desktop"]["path"], shots["desktop"]["size"], {}, drawn=shots["desktop"]["drawn"], sizes=shots)
        _last_image.update(path=shots["desktop"]["path"], width=1366, form=form)
    counts = rep["sizes"]
    total = {k: sum(c.get(k, 0) for c in counts.values()) for k in ("containers", "auto", "free", "labels", "buttons", "inputs", "images")}
    missing = sum(1 for nm in rep["icons"].values() if nm not in images)
    _training({"event": "prompt", "source": "figma-autolayout", "form": form, "frames": {s: f["id"] for s, f in frames}, "counts": counts})
    say = (f"Built {form} from the Figma Auto Layout in {time.time() - t0:.1f} s: {', '.join(f'{s} page' for s, _f in frames)}; "
           f"{total['containers']} containers ({total['auto']} Auto Layout, {total['free']} free), {total['labels']} labels, "
           f"{total['buttons']} buttons, {total['inputs']} inputs, {total['images']} pictures, {len(created)} new skins.")
    if rep["regions"]:
        pics = sum(1 for r in rep["regions"] if r["decision"] != "widgets")
        say += f" {len(rep['regions'])} part{'s' if len(rep['regions']) != 1 else ''} too complex for Visualizer to draw: {pics} shown as a picture."
    return {"ok": True, "say": say, "form": form, "seconds": round(time.time() - t0, 1), "counts": counts, "total": total, "regions": rep["regions"],
            "notes": rep["notes"][:12], "skins": len(created), "missing_images": missing,
            "warn": (f"{missing} icons are empty boxes: Figma would not export them. {note}" if missing else ""),
            "stages": {"read": {"ms": round((t_read - t0) * 1000), "layers": {}, "icons": len(rep["icons"]) - missing, "missing_icons": missing,
                                "note": note, "cached": not note},
                       "plan": {"ms": round((time.time() - t_read) * 1000), "lines": 0, "breakpoints": [s for s, _f in frames if s != "desktop"],
                                "autolayout": total}},
            "frames": {s: {"id": f["id"], "name": f.get("name", ""), "w": round(f["absoluteBoundingBox"]["width"])} for s, f in frames},
            **_state()}


REGIONS_FILE = DATA / "figma_regions.json"     # complex Figma region id -> "image" | "widgets" | "upload:<file>"


def _region_decisions():
    try:
        return json.loads(REGIONS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _draw_regions(frames, regions, pictures, icons, images_dir):
    """Draw the region pictures Figma did not give: a background's decoration (its own fill and the shapes behind the
    content), or an illustration while Figma's export is limited. -> ids drawn here (not Figma's own picture)."""
    _figma()
    from drawframe import draw
    figma = _figma()
    nodes = {}
    for _size, frame in frames:
        for n in figma.descend(frame):
            nodes[n.get("id")] = n
    pics = {nid: str(images_dir / nm) for nid, nm in icons.items() if (images_dir / nm).exists()}
    drawn = set()
    for reg in regions:
        nm = pictures.get(reg["id"])
        n = nodes.get(reg["id"])
        if not nm or not n or (images_dir / nm).exists():
            continue
        if reg["kind"] == "background":
            keep = set(reg["decor"])
            n = {**n, "children": [k for k in n.get("children") or [] if k.get("id") in keep]}
        try:
            if draw(n, pics, images_dir / nm, scale=2):
                drawn.add(reg["id"])
        except Exception as e:      # noqa: BLE001  (no picture: the part is built as widgets)
            print(f"Could not draw {reg['name']}: {e}", flush=True)
    return drawn


@app.post("/api/figma/region")
async def figma_region(req: Request):
    """{"id": Figma node id, "decision": "image" | "widgets"} -> remembered for the next build of that frame."""
    body = await req.json()
    nid, decision = str(body.get("id") or ""), body.get("decision")
    if not re.fullmatch(r"[0-9]+:[0-9]+(?:;[0-9:]+)*", nid) or decision not in ("image", "widgets"):
        return {"ok": False, "say": "Pick a part and a choice."}
    d = _region_decisions()
    d[nid] = decision
    REGIONS_FILE.write_text(json.dumps(d, indent=1), encoding="utf-8")
    return {"ok": True}


@app.post("/api/figma/region-upload")
async def figma_region_upload(req: Request, id: str):
    """Raw image bytes for a complex part: it becomes that part's picture (PNG), from the next build on."""
    if not re.fullmatch(r"[0-9]+:[0-9]+(?:;[0-9:]+)*", id):
        return {"ok": False, "say": "Not a Figma part."}
    raw = await req.body()
    import io
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
    except Exception:      # noqa: BLE001
        return {"ok": False, "say": "That file is not an image Saywright can read (PNG or JPEG)."}
    nm = f"up{hashlib.sha1(raw).hexdigest()[:10]}.png"
    (DATA / "images").mkdir(parents=True, exist_ok=True)
    im.convert("RGBA").save(DATA / "images" / nm)
    d = _region_decisions()
    d[id] = f"upload:{nm}"
    REGIONS_FILE.write_text(json.dumps(d, indent=1), encoding="utf-8")
    return {"ok": True, "picture": nm, "size": list(im.size)}


@app.get("/api/figma/region-picture")
def figma_region_picture(name: str):
    if not re.fullmatch(r"(?:fig|up)[0-9a-f]{10}d?\.png", name) or not (DATA / "images" / name).exists():
        return JSONResponse({"ok": False}, status_code=404)
    return FileResponse(DATA / "images" / name, media_type="image/png")


@app.post("/api/figma/autolayout")
async def figma_autolayout(req: Request):
    """{"links": {"desktop"|"tablet"|"mobile": frame link}, "name"?} -> the form, built from the frames' Auto Layout."""
    figma = _figma()
    body = await req.json()
    links = {}
    for bp, link in (body.get("links") or {}).items():
        if bp in SLOTS and link:
            try:
                key, node = figma.parse_link(str(link))
            except figma.FigmaError as e:
                return {"ok": False, "say": f"{bp.title()}: {e}"}
            links[bp] = _figma_link(key, node)
    try:
        return await run_in_threadpool(_figma_autolayout, links, str(body.get("name") or ""))
    except figma.FigmaError as e:
        return {"ok": False, "say": str(e)}
    except Exception as e:     # noqa: BLE001  (a converter failure: report it, never stop the backend)
        import traceback
        traceback.print_exc()
        return {"ok": False, "say": f"Could not build from Figma: {type(e).__name__}: {e}"}


# ---------- a page per size (figma.run_sizes): the same words on every size ----------
SIZE_PAGES = ("flxPage", "flxPageTab", "flxPageMob")


def _page_of(idx, wid):
    """The size page (flxPage / flxPageTab / flxPageMob) a widget is on, or None."""
    while wid in idx:
        node, parent = idx[wid]
        if parent is None:
            return None
        if parent.id == "flxMain":
            return wid if wid in SIZE_PAGES else None
        wid = parent.id
    return None


def _sync_twins(before):
    """A form built with a page per size has each widget once per page. Words changed on one page (the text of a label,
    button or link, a text box's placeholder) go to the same widget on the other pages: the same type with the same old
    words, the k-th such on its page. Sizes, skins and places stay per page. -> what was said, or ""."""
    after = tree_index(session.root)
    if not any(p in after for p in SIZE_PAGES[1:]):
        return ""
    old = tree_index(before)

    def walk(n):
        yield n
        for c in n.children:
            yield from walk(c)

    ops, sizes = [], set()
    for wid, (node, _p) in after.items():
        if wid not in old:
            continue
        was = old[wid][0]
        page = _page_of(after, wid)
        if not page:
            continue
        for key in ("text", "placeholder"):
            then, now = was.attrs.get(key), node.attrs.get(key)
            if not isinstance(then, str) or then == now or now is None:
                continue
            mine = [n.id for n in walk(old[page][0]) if n.type == node.type and n.attrs.get(key) == then]
            if wid not in mine:
                continue
            k = mine.index(wid)
            for other in SIZE_PAGES:
                if other == page or other not in old:
                    continue
                twins = [n.id for n in walk(old[other][0]) if n.type == node.type and n.attrs.get(key) == then]
                if k < len(twins) and twins[k] in after and after[twins[k]][0].attrs.get(key) == then:
                    ops.append({"op": "set", "id": twins[k], "attrs": {key: now}})
                    sizes.add({"flxPage": "desktop", "flxPageTab": "tablet", "flxPageMob": "phone"}[other])
    if not ops:
        return ""
    result = session.edit(ops, f"panel: the same words on the other sizes ({len(ops)})")
    if result.get("ok") is False:
        return ""
    _refresh_canvas()
    return f"Also changed on the {' and '.join(sorted(sizes))} page{'s' if len(sizes) > 1 else ''} (Undo twice to take both back)."


# ---------- components and segments (parts.py) ----------
def _measure():
    """Every widget's box on the canvas at desktop and at both ends of tablet and mobile."""
    widths = sorted({1366} | {w for r in BP_RANGE.values() for w in r})
    res = _boxes(session.root.id, ",".join(map(str, widths)))
    if res is None:
        raise ValueError("the canvas could not be measured")
    return res


def _parts_state():
    comps = parts.components(PROJECT, _library(), catalogue)
    found = parts.scan(session.root, comps)
    used = {}
    for n in parts._walk(session.root):
        if n.type == "component":
            used[n.attrs.get("ref")] = used.get(n.attrs.get("ref"), 0) + 1
    lib = _library().meta()
    listed = [{"folder": f, "name": f.split(".")[-1], "where": c["where"], "widgets": parts.size(c["tree"]) if c["tree"] else 0,
               "uses": used.get(f, 0), "from": c["meta"].get("from")} for f, c in comps.items()]
    listed.sort(key=lambda c: (c["where"] != "saywright", c["name"].lower()))
    tmpls = []
    for key, t in sorted(catalogue.templates.items()):
        if not key.startswith("desktop/"):
            continue
        file = key.split("/", 1)[1]
        mine = lib["segments"].get(file)
        tmpls.append({"file": file, "row": t["root"], "where": "saywright" if mine else "project",
                      "rows": (mine or {}).get("rows"), "from": (mine or {}).get("from"),
                      "uses": sum(1 for n in parts._walk(session.root) if n.type == "segment" and n.attrs.get("template") == t["root"])})
    tmpls.sort(key=lambda t: (t["where"] != "saywright", t["file"].lower()))
    return {"ok": True, "form": session.root.id, **found, "components": listed, "segments": tmpls}


def _parts_edit(ops, label, info, say):
    result = session.edit(ops, label)
    if not result.get("ok"):
        return {"ok": False, "say": result.get("say")}
    _refresh_canvas()
    return {"ok": True, "say": say, **info}


def _ids_or_selected(ids):
    ids = [i for i in (ids or []) if i]
    return ids or ([session.selected] if session.selected else [])


def _make_component(name, ids):
    ids = _ids_or_selected(ids)
    try:
        ops, info = parts.make_component(name, ids, session.root, catalogue, _library(), PROJECT, CANVAS_PROJECT,
                                         tmpl_mod.build(_template_roots())[0], _measure(), BP_RANGE)
    except (ValueError, KeyError) as e:
        return {"ok": False, "say": str(e)}
    session.components = sorted(catalogue.components)
    n = len(info["instances"])
    return _parts_edit(ops, f"panel: component {name} from {', '.join(ids)}", info,
                       f"Made the component {name} ({info['widgets']} widgets) and put it in {n} place{'s' if n != 1 else ''}. "
                       f"It goes into {PROJECT.name} when you save.")


def _use_component(folder, ids):
    try:
        ops, info = parts.use_component(folder, ids, session.root, parts.components(PROJECT, _library(), catalogue), _measure(), BP_RANGE)
    except (ValueError, KeyError) as e:
        return {"ok": False, "say": str(e)}
    n = len(info["instances"])
    return _parts_edit(ops, f"panel: use {folder} for {', '.join(ids)}", info,
                       f"{folder.split('.')[-1]} now stands in {n} place{'s' if n != 1 else ''}.")


def _make_segment(name, ids):
    try:
        ops, info = parts.make_segment(name, ids, session.root, catalogue, _library(), CANVAS_PROJECT,
                                       tmpl_mod.build(_template_roots())[0], _measure(), BP_RANGE, PROJECT)
    except (ValueError, KeyError) as e:
        return {"ok": False, "say": str(e)}
    return _parts_edit(ops, f"panel: segment {name} from {', '.join(ids)}", info,
                       f"Made the list {info['segment']}: {info['rows']} rows drawn from one row template, {info['template']}. "
                       f"It goes into {PROJECT.name} when you save.")


def _size_new_components(ops):
    """A component added by voice gets the size it was made at: the project's instance template is 100% x 100%, which in
    a stacked panel is as tall as the whole screen."""
    idx = tree_index(session.root)
    meta = _library().meta()["components"]
    fix = []
    for op in ops:
        if op.get("op") == "add" and op.get("type") == "component":
            node = idx.get(op.get("id")) or next(((n, p) for n, p in idx.values() if n.type == "component" and n.id == session.last), None)
            if node and "h" not in node[0].attrs:
                ref = node[0].attrs.get("ref")
                fix.append({"op": "set", "id": node[0].id, "attrs": {"w": node[0].attrs.get("w", (meta.get(ref) or {}).get("w", "100%")), "h": (meta.get(ref) or {}).get("h", "100dp")}})
    if fix:
        session.edit(fix, "panel: size of the new component")


def _insert_component(folder):
    comps = parts.components(PROJECT, _library(), catalogue)
    if folder not in comps:
        return {"ok": False, "say": f"No component {folder}."}
    parent = ops_default_parent(session.root, session.selected)
    sel = tree_index(session.root).get(session.selected)
    after = session.selected if sel and sel[1] is parent else None
    ops, iid = parts.insert_ops(folder, comps, session.root, parent.id, after)
    return _parts_edit(ops, f"panel: add component {folder}", {"id": iid}, f"Added {folder.split('.')[-1]} as {iid} in {parent.id}.")


from voice.ops import default_parent as ops_default_parent  # noqa: E402

MAKE_PART = re.compile(r"^(?:please\s+)?(?:make|turn|save)\s+(this|it|that|these|[A-Za-z]\w*)\s+(?:(?:in)?to\s+|as\s+)?(?:a\s+|an\s+)?(?:new\s+)?"
                       r"(component|segment|list)\s*(?:(?:called|named)\s+)?([A-Za-z][A-Za-z0-9 ]*)?\s*$", re.I)


def _parts_command(text):
    """"make this a component called ProductCard", "turn flxRows into a list called Account"."""
    m = MAKE_PART.match(text.strip())
    if not m:
        return None
    who, kind, name = m.group(1), m.group(2).lower(), (m.group(3) or "").strip()
    name = "".join(w[:1].upper() + w[1:] for w in name.split()) if name else ""
    wid = session.selected if who.lower() in ("this", "it", "that", "these") else who
    if not wid or wid not in tree_index(session.root):
        return {"ok": False, "path": "parts", "say": "Select the panel first, or name it."}
    if kind == "component":
        if not name:
            name = parts.suggest_name([tree_index(session.root)[wid][0]])
        group = next((g for g in parts.scan(session.root, {})["groups"] if wid in g["ids"]), None)
        return {**_make_component(name, group["ids"] if group else [wid]), "path": "parts"}
    group = next((g for g in parts.scan(session.root, {})["groups"] if wid in g["ids"] or g.get("parent") == wid), None)
    if not group:
        return {"ok": False, "path": "parts", "say": f"{wid} is not one of 2 or more panels built the same way, so there is no list to make."}
    return {**_make_segment(name or group["name"], group["ids"]), "path": "parts"}


@app.get("/api/parts")
def parts_list():
    """Repeated panels in the open form, look-alikes of existing components, and the project's components and row templates."""
    return _parts_state()


@app.post("/api/parts/component")
async def parts_component(req: Request):
    body = await req.json()
    out = await run_in_threadpool(_make_component, (body.get("name") or "").strip(), body.get("ids"))
    return {**out, **_state()}


@app.post("/api/parts/use")
async def parts_use(req: Request):
    body = await req.json()
    out = await run_in_threadpool(_use_component, body.get("folder"), body.get("ids") or [])
    return {**out, **_state()}


@app.post("/api/parts/segment")
async def parts_segment(req: Request):
    body = await req.json()
    out = await run_in_threadpool(_make_segment, (body.get("name") or "").strip(), body.get("ids") or [])
    return {**out, **_state()}


@app.post("/api/parts/insert")
async def parts_insert(req: Request):
    body = await req.json()
    return {**_insert_component(body.get("folder")), **_state()}


if __name__ == "__main__":
    port = int(os.environ.get("SAYWRIGHT_PORT", "8770"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
