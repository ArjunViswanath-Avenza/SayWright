"""Components and segments: structures a form repeats become Visualizer components (userwidgets) or segment row
templates, and components the project already has are reused.

  scan(root, cat)            repeated groups in the form (same widgets, same skins, same sizes; only words differ),
                             lists among them (3+ in a row, one under another: a segment), and panels that look like
                             a component the project or the library already has
  make_component(...)        writes userwidgets/com.<project>.saywright.<Name> into the library and the canvas project,
                             and returns the edit ops that put an instance where each copy was (words as overrides)
  use_component(...)         the ops for an existing component in place of look-alike panels
  make_segment(...)          writes templates/desktop/segments/seg<Name>.sm (+ its row controller) and returns the ops
                             that put one Segment, one data row per copy, where the copies were

The library (Saywright's own components and templates for one project) is a small project tree:
  <lib>/userwidgets/<ns>.<Name>/...   <lib>/templates/desktop/segments/<seg>.sm/...   <lib>/controllers/desktop/...
  <lib>/meta.json   {"components": {folder: {...}}, "segments": {file: {...}}}
It is copied into the canvas project at once and into the real project on Save (only what the saved form uses).
File shapes copied from AvenzaBank's own (header2 component, segAccount template); Visualizer hangs on a broken
template (segDetails, 2026-10-13), so every file a real one has is written.
"""
import copy
import json
import pathlib
import re
import shutil

from vcp.catalogue import Catalogue
from vcp.extract import Ctx
from vcp.generate import generate_form
from vcp.sm_io import new_kuid, read_json, write_json
from vcp.spec import Node, TYPE_OF, format_spec
from voice.export import ACTIONS, CONTROLLER, normalise
from voice.ops import index as tree_index

BP = re.compile(r"^(b\d+)\.(.+)$")
CONTENT = {"text", "placeholder", "src", "items", "selected", "date"}     # what may differ between copies
PLACE = {"top", "left", "right", "bottom", "cx", "cy", "w", "h", "minw", "minh", "maxw", "maxh", "visible", "z"}
OVERRIDE = {"text": "text", "placeholder": "placeholder", "src": "src"}  # spec attr -> instance override (dataDiffs) key
CONTAINERS = ("flex", "scrollflex")
NAME = re.compile(r"^[A-Za-z][A-Za-z0-9]{2,39}$")

# userwidgetmodel.json of AvenzaBank's header2 (masterType 0: instances keep overrides in dataDiffs)
UW_WRAPPER = {
    "@class": "com.kony.gen.viz.model.container.KVizForm", "DNDConfig": None, "_margin_": [0, 0, 0, 0], "_orientation_": 1,
    "_padding_": [0, 0, 0, 0], "_percent_": True, "_title_": None, "addWidgetsdone": False, "allboxes": [],
    "breakpointInfo": {"b1": {"width": 1366}, "b2": {"width": 1024}, "b3": {"width": 640}}, "canUpdateUI": True,
    "canvasWidth": 1200, "containerweight": 100, "currentLocale": "default", "device": "desktopweb", "displayorientation": 3,
    "enabledforidletimeout": False, "globalUserWidgetRefs": [], "id": "userwidgetmodel", "info": None, "initdone": False,
    "inputaccessoryviewtype": 4, "intransitionconfig": {"formTransition": "None"}, "iscustomlayout": False, "isvisible": True,
    "layouttype": 2, "masterType": 0, "name": "kony.ui.Form2", "needappmenu": True, "outtransitionconfig": {"formTransition": "None"},
    "paddinginpixel": False, "platform": "desktopweb", "prevDevice": "desktopweb", "prevPlatform": "desktopweb",
    "retaincontentalignment": False, "retainflexpositionproperties": False, "retainscrollposition": False, "titlebar": True,
    "type": 3, "wType": "Form"}
# segAccount.json: a row template's wrapper
SEG_WRAPPER = {
    "@class": "com.kony.gen.viz.model.container.KVizScrollFlexForm", "DNDConfig": None, "_margin_": [0, 0, 0, 0], "_orientation_": 1,
    "_padding_": [0, 0, 0, 0], "_percent_": True, "_title_": None, "addWidgetsdone": False, "allboxes": [],
    "breakpointInfo": {"b1": {"width": 1366}, "b2": {"width": 1024}, "b3": {"width": 640}}, "canUpdateUI": True,
    "canvasWidth": 1200, "containerId": True, "containerweight": 100, "currentLocale": "default", "device": "desktopweb",
    "displayorientation": 3, "enabledforidletimeout": False, "info": None, "initdone": False, "inputaccessoryviewtype": 4,
    "intransitionconfig": {"formTransition": "None"}, "iscustomlayout": False, "isvisible": True, "name": "kony.ui.Form2",
    "needappmenu": True, "outtransitionconfig": {"formTransition": "None"}, "paddinginpixel": False, "platform": "desktopweb",
    "prevDevice": "desktopweb", "prevPlatform": "desktopweb", "retaincontentalignment": False,
    "retainflexpositionproperties": False, "retainscrollposition": False, "titlebar": True, "type": 3, "wType": "Form"}
KUID = re.compile(r"^[a-z][0-9a-f]{31}$")


# ---------- structure ----------
def _base(key):
    m = BP.match(key)
    return m.group(2) if m else key


def sig(n, root=True):
    """Same widgets, nesting, skins and sizes; words, pictures and (for the top panel) its own place may differ."""
    attrs = tuple(sorted((k, json.dumps(v, sort_keys=True)) for k, v in n.attrs.items()
                         if _base(k) not in CONTENT and not (root and _base(k) in PLACE)))
    return (n.type, attrs, tuple(sig(c, False) for c in n.children))


GEOM = PLACE - {"visible", "z"}
NEAR_DP, NEAR_PCT = 12.0, 2.0      # the Figma fit nudges copies by a few dp; more than this is a different design


def shape(n, root=True):
    """sig() without sizes and places: copies the fit nudged by a few dp still have the same shape."""
    attrs = tuple(sorted((k, json.dumps(v, sort_keys=True)) for k, v in n.attrs.items()
                         if _base(k) not in CONTENT and _base(k) not in GEOM and not (root and _base(k) in PLACE)))
    return (n.type, attrs, tuple(shape(c, False) for c in n.children))


def _eff(n, key):
    m = BP.match(key)
    return n.attrs.get(key, n.attrs.get(m.group(2)) if m else None)


def _near(a, b):
    if a == b:
        return True
    for unit, limit in (("dp", NEAR_DP), ("%", NEAR_PCT)):
        if isinstance(a, str) and isinstance(b, str) and a.endswith(unit) and b.endswith(unit):
            try:
                return abs(float(a[:-len(unit)]) - float(b[:-len(unit)])) <= limit
            except ValueError:
                return False
    return False


def close(a, b, root=True):
    """Same shape and every size and place within a few dp / % (the top panel's own place is the instance's)."""
    for x, y in _pairs(a, b):
        if root and x is a:
            continue
        keys = {k for k in list(x.attrs) + list(y.attrs) if _base(k) in GEOM}
        if any(not _near(_eff(x, k), _eff(y, k)) for k in keys):
            return False
    return True


def loose(n):
    """For matching an existing component: widget types, nesting and skins only."""
    return (n.type, n.attrs.get("skin") or "", tuple(loose(c) for c in n.children))


def fits(tree, n, root=True):
    """n is built like the component tree: same types and nesting, same skins where the form names one (a widget the form
    leaves on its template's skin shows that skin's name in the component's JSON)."""
    if tree.type != n.type or len(tree.children) != len(n.children):
        return False
    if not root and n.attrs.get("skin") and n.attrs.get("skin") != tree.attrs.get("skin"):
        return False
    return all(fits(a, b, False) for a, b in zip(tree.children, n.children))


def size(n):
    return 1 + sum(size(c) for c in n.children)


def _words(n):
    out = []
    for c in _walk(n):
        if isinstance(c.attrs.get("text"), str):
            out.append(c.attrs["text"])
    return out


def _walk(n):
    yield n
    for c in n.children:
        yield from _walk(c)


def _pairs(a, b):
    """Widgets in the same place in two trees of the same shape."""
    yield a, b
    for x, y in zip(a.children, b.children):
        yield from _pairs(x, y)


def suggest_name(nodes):
    """flxCardSavings, flxCardCurrent -> Card; else the first words they share; else Item."""
    stems = [re.sub(r"^(flx|seg|cmp)", "", n.id) for n in nodes]
    pre = stems[0]
    for s in stems[1:]:
        while pre and not s.startswith(pre):
            pre = pre[:-1]
    pre = re.sub(r"\d+$", "", pre)
    pre = re.match(r"[A-Z][a-z0-9]*(?:[A-Z][a-z0-9]+)*", pre or "")
    name = pre.group(0) if pre else ""
    if len(name) < 3:     # nothing shared: say what it is (each copy's words differ, so they make a poor name)
        n = nodes[0]
        name = "Card" if n.attrs.get("skin") and len(_words(n)) >= 2 else "Row" if n.attrs.get("layout") == "horizontal" else "Item"
    name = name[:30] or "Item"
    return name if len(name) >= 3 else name + "Item"


# ---------- library ----------
class Library:
    def __init__(self, folder):
        self.dir = pathlib.Path(folder)
        self.meta_file = self.dir / "meta.json"

    def meta(self):
        if self.meta_file.exists():
            return json.loads(self.meta_file.read_text(encoding="utf-8"))
        return {"components": {}, "segments": {}}

    def write_meta(self, m):
        self.dir.mkdir(parents=True, exist_ok=True)
        self.meta_file.write_text(json.dumps(m, indent=1), encoding="utf-8")

    def install(self, project):
        """Copy every library part into a project (the canvas copy)."""
        for sub in ("userwidgets", "templates", "controllers"):
            src = self.dir / sub
            if src.is_dir():
                shutil.copytree(src, pathlib.Path(project) / sub, dirs_exist_ok=True)

    def register(self, cat):
        """Make the catalogue (and so the validator, generator and voice rules) know the library parts."""
        if not self.dir.is_dir():
            return
        lib = Catalogue(self.dir)
        cat.components.update(lib.components)
        cat.comp_by_kuid.update(lib.comp_by_kuid)
        cat.templates.update(lib.templates)
        cat.tmpl_by_kuid.update(lib.tmpl_by_kuid)

    def publish(self, root, project, maker):
        """Save: copy the parts this form uses into the real project, with their skins and images. -> names copied."""
        m, done = self.meta(), []
        refs = {n.attrs.get("ref") for n in _walk(root) if n.type == "component"}
        tmpls = {n.attrs.get("template") for n in _walk(root) if n.type == "segment"}
        for folder, info in m["components"].items():
            if folder in refs:
                shutil.copytree(self.dir / "userwidgets" / folder, pathlib.Path(project) / "userwidgets" / folder, dirs_exist_ok=True)
                maker.publish(info.get("spec", ""))
                done.append(folder)
        for file, info in m["segments"].items():
            if info["root"] in tmpls:
                shutil.copytree(self.dir / "templates" / "desktop" / "segments" / f"{file}.sm",
                                pathlib.Path(project) / "templates" / "desktop" / "segments" / f"{file}.sm", dirs_exist_ok=True)
                ctl = f"{info['root']}Controller"
                shutil.copytree(self.dir / "controllers" / "desktop" / ctl, pathlib.Path(project) / "controllers" / "desktop" / ctl,
                                dirs_exist_ok=True)
                maker.publish(info.get("spec", ""))
                done.append(file)
        return done


# ---------- what the form repeats ----------
def _tree_of(folder, cat):
    """A component's or template's .sm folder -> spec-like Node tree (types, skins, words) below its wrapper."""
    ws = {}
    for f in pathlib.Path(folder).glob("*.json"):
        w = read_json(f)
        if "wType" in w and "id" in w:
            ws[w["id"]] = w
    body = {k: w for k, w in ws.items() if w["wType"] != "Form"}
    roots = [w for w in body.values() if w.get("parent") not in body]
    if len(roots) != 1:
        return None

    def node(w):
        n = Node(TYPE_OF.get(w["wType"], "w:" + w["wType"]), w["id"])
        if w.get("_skin_"):
            n.attrs["skin"] = cat.skin_name(w["_skin_"])
        for jkey, key in (("_text_", "text"), ("_placeholder_", "placeholder"), ("_src_", "src")):
            if isinstance(w.get(jkey), str):
                n.attrs[key] = w[jkey]
        for bp, vals in (w.get("responsiveData") or {}).items():       # words on one breakpoint (Figma per-frame text)
            if isinstance(vals, dict) and isinstance(vals.get("text"), str):
                n.attrs[f"{bp}.text"] = vals["text"]
        n.children = [node(body[c]) for c in w.get("children") or [] if c in body]
        return n

    return node(roots[0])


def components(project, lib, cat):
    """Every component the canvas can use: {folder: {tree, where, kuid}} (where: 'saywright' | 'project')."""
    made = lib.meta()["components"]
    out = {}
    for folder in sorted(cat.components):
        sm = None
        for base in (lib.dir, pathlib.Path(project)):
            p = base / "userwidgets" / folder / "userwidgetmodel.sm"
            if p.is_dir():
                sm = p
                break
        tree = _tree_of(sm, cat) if sm else None
        out[folder] = {"tree": tree, "where": "saywright" if folder in made else "project", "kuid": cat.components[folder]["kuid"],
                       "meta": made.get(folder, {})}
    return out


def scan(root, comps):
    """-> {"groups": [...], "matches": [...]} for the open form."""
    idx = tree_index(root)
    main = root.children[0].id if root.children else None
    cands = [n for n, _p in idx.values() if n.type in CONTAINERS and n.id != main and size(n) >= 3 and _words(n)]
    by = {}
    for n in cands:
        by.setdefault(shape(n), []).append(n)
    groups = []
    for same in by.values():       # within one shape, copies close enough to each other
        clusters = []
        for n in same:
            home = next((c for c in clusters if close(c[0], n)), None)
            if home:
                home.append(n)
            else:
                clusters.append([n])
        groups += [c for c in clusters if len(c) >= 2]
    member = {n.id: i for i, g in enumerate(groups) for n in g}
    # a panel that only holds copies of another group (a row of two cards) is not the unit: the card is
    def holder(c):
        return bool(c.children) and all(x.type in CONTAINERS and x.id in member for x in c.children)

    groups = [g for g in groups if not all(holder(c) for c in g)]
    groups.sort(key=lambda g: -size(g[0]) * len(g))
    inside = set()     # widgets already inside a bigger group's copies: their own repeats come with it
    out = []
    for g in groups:
        if all(n.id in inside for n in g):
            continue
        for n in g:
            inside.update(c.id for c in _walk(n) if c is not n)
        parents = {idx[n.id][1].id for n in g}
        parent = idx[g[0].id][1]
        ids = [c.id for c in parent.children]
        pos = sorted(ids.index(n.id) for n in g) if len(parents) == 1 else []
        listy = (len(parents) == 1 and len(g) >= 3 and pos == list(range(pos[0], pos[0] + len(g)))
                 and parent.attrs.get("layout") == "vertical"
                 and all(v == "vertical" for k, v in parent.attrs.items() if k.endswith(".layout")))
        out.append({"ids": [n.id for n in g], "count": len(g), "widgets": size(g[0]), "name": suggest_name(g),
                    "words": [(_words(n) or [""])[0] for n in g], "list": listy, "parent": parent.id if len(parents) == 1 else None})
    matches = []
    for folder, c in comps.items():
        if not c["tree"] or size(c["tree"]) < 3:
            continue
        # the top panel's skin too: a card is a card by its look
        hits = [n for n in cands if fits(c["tree"], n) and (n.attrs.get("skin") or "") in ("", c["tree"].attrs.get("skin") or "")
                and size(c["tree"]) == size(n)]
        if hits:
            matches.append({"component": folder, "short": folder.split(".")[-1], "where": c["where"], "ids": [n.id for n in hits]})
    return {"groups": out, "matches": matches}


# ---------- sizes ----------
def place_attrs(n, boxes, bp_range):
    """The copy's own place and size, for the instance: 'preferred' becomes the measured dp (an instance does not
    grow with what is inside it; the component's top panel is 100% of the instance)."""
    out = {k: v for k, v in n.attrs.items() if _base(k) in PLACE}
    for dim, i in (("h", 3), ("w", 2)):
        def measured(widths):
            got = [boxes[str(w)][n.id]["box"][i] - boxes[str(w)][n.id]["box"][i - 2] for w in widths if n.id in boxes.get(str(w), {})]
            return f"{round(max(got))}dp" if got else None
        if out.get(dim) == "preferred":
            out[dim] = measured([1366]) or "100dp"
        for bp in ("b2", "b3"):
            if n.attrs.get(f"{bp}.{dim}", n.attrs.get(dim)) == "preferred":     # preferred there, set or inherited
                v = measured(bp_range[bp])
                if v:
                    out[f"{bp}.{dim}"] = v
    return out


# ---------- make / use ----------
def _unique(name, taken):
    cand, i = name, 2
    while cand in taken:
        cand, i = f"{name}{i}", i + 1
    return cand


def _generate(form_node, cat, templates):
    ctx = Ctx(cat, templates, "desktop")
    return generate_form(normalise(form_node), ctx)


def _skins_of(widgets):
    return sorted({v for w in widgets.values() for k in ("_skin_", "focusskin", "hoverskin") for v in [w.get(k)]
                   if isinstance(v, str) and KUID.match(v)})


def _overrides(comp_tree, node):
    """Words and pictures where this copy differs from the component: set.<inner>.<key>."""
    out = {}
    for c, n in _pairs(comp_tree, node):
        for key, jkey in OVERRIDE.items():
            if key in n.attrs and n.attrs[key] != c.attrs.get(key):
                out[f"set.{c.id}.{jkey}"] = n.attrs[key]
        resp = {}
        for bp in ("b2", "b3"):     # words on one breakpoint: this copy's there, else its own words (the component's may differ)
            if f"{bp}.text" in c.attrs or f"{bp}.text" in n.attrs:
                mine = n.attrs.get(f"{bp}.text", n.attrs.get("text"))
                if mine != c.attrs.get(f"{bp}.text", c.attrs.get("text")) and isinstance(mine, str):
                    resp.setdefault(bp, {})["text"] = mine
        if resp:
            out[f"set.{c.id}.responsiveData"] = resp
    return out


ROLE = {"label": "lblText", "button": "btnAction", "image": "imgIcon", "flex": "flxGroup", "scrollflex": "flxScroll",
        "textbox": "tbxField", "textarea": "txaField", "listbox": "lstChoice", "calendar": "calDate", "richtext": "rtxText"}


def neutral_ids(tree):
    """Inner ids named after the first copy's words (lblSavingsAccount) read wrong in every other copy: name them by
    what they are, in order (lblTitle for the first text, then lblText, lblText2 ...)."""
    taken, first_label = {tree.id}, True
    for n in list(_walk(tree))[1:]:
        base = ROLE.get(n.type, "w" + n.type.capitalize())
        if n.type == "label" and first_label:
            base, first_label = "lblTitle", False
        n.id = _unique(base, taken)
        taken.add(n.id)
    return tree


def _instance_ops(nodes, folder, comp_tree, root, boxes, bp_range, cls):
    taken = set(tree_index(root))
    ops, ids = [], []
    for n in nodes:
        iid = _unique(cls[0].lower() + cls[1:], taken)
        taken.add(iid)
        ids.append(iid)
        attrs = {"ref": folder, **place_attrs(n, boxes, bp_range), **_overrides(comp_tree, n)}
        parent = tree_index(root)[n.id][1]
        ops.append({"op": "add", "type": "component", "id": iid, "parent": parent.id, "after": n.id, "attrs": attrs})
        ops.append({"op": "remove", "id": n.id})
    return ops, ids


def make_component(name, ids, root, cat, lib, project, canvas_project, templates, boxes, bp_range):
    """-> (ops, info). Writes the component into the library and the canvas project, registers it."""
    if not NAME.match(name or ""):
        raise ValueError("A component name is 3 to 40 letters and digits, starting with a letter.")
    idx = tree_index(root)
    nodes = [idx[i][0] for i in ids if i in idx]
    if not nodes:
        raise ValueError("Pick a panel first.")
    if any(n.type not in CONTAINERS for n in nodes):
        raise ValueError("Only a panel (flex) can become a component.")
    if any(shape(n) != shape(nodes[0]) or not close(nodes[0], n) for n in nodes[1:]):
        raise ValueError("Those panels are not the same inside, so one component cannot stand for all of them.")
    ns = "com." + (re.sub(r"[^a-z0-9]", "", pathlib.Path(project).name.lower()) or "app") + ".saywright"
    folder = f"{ns}.{name}"
    if folder in cat.components or any(f.split(".")[-1] == name for f in cat.components):
        raise ValueError(f"There is already a component called {name}.")
    first = copy.deepcopy(nodes[0])
    first.id = name
    first.attrs = {k: v for k, v in first.attrs.items() if _base(k) not in PLACE}
    first.attrs.update({"w": "100%", "h": "100%", "top": "0dp", "left": "0dp"})
    neutral_ids(first)
    form = Node("form", "userwidgetmodel", children=[first])
    widgets = _generate(form, cat, templates)
    gen_form = widgets.pop("userwidgetmodel")
    wrapper = {**copy.deepcopy(UW_WRAPPER), "kuid": "u" + new_kuid()[1:], "children": [name]}
    if gen_form.get("_skin_"):
        wrapper["_skin_"] = gen_form["_skin_"]
    widgets[name].pop("controllerInfo", None)
    widgets[name]["vizProps"] = {"hidewidgethierarchy": False}      # as on AvenzaBank's own component roots
    if not widgets[name].get("responsiveData"):
        widgets[name].pop("responsiveData", None)
    base = lib.dir / "userwidgets" / folder
    if base.exists():
        shutil.rmtree(base)
    sm = base / "userwidgetmodel.sm"
    sm.mkdir(parents=True)
    write_json(sm / "userwidgetmodel.json", wrapper)
    for wid, w in widgets.items():
        w["pf"] = "userwidgetmodel"
        write_json(sm / f"{wid}.json", w)
    write_json(base / "uwProperties.json", {
        "classname": name, "namespace": ns, "version": "1.0.0",
        "definitions": {"apis": {"custom": [], "passthrough": []}, "events": {"custom": [], "passthrough": []},
                        "groups": {"apis": [], "events": [], "properties": [], "widgets": []},
                        "properties": {"custom": [], "passthrough": []}, "widgets": {"expose": [], "passthrough": []}}})
    media = sorted({n.attrs["src"] for n in _walk(first) if isinstance(n.attrs.get("src"), str)})
    write_json(base / "uwDependencies.json", {"media": media, "skins": _skins_of(widgets)})
    req = base / "modules" / "require"
    req.mkdir(parents=True)
    (req / f"{name}Controller.js").write_text("define(function() {\n\n\treturn {\n\t\tconstructor: function(baseConfig, layoutConfig, pspConfig) {\n\n\t\t},\n\t\t//Logic for getters/setters of custom properties\n\t\tinitGettersSetters: function() {\n\n\t\t}\n\t};\n});", encoding="utf-8")
    (req / f"{name}ControllerActions.js").write_text("define({\n    /*\n      This is an auto generated file and any modifications to it may result in corruption of the action sequence.\n    */\n});", encoding="utf-8")
    shutil.copytree(base, pathlib.Path(canvas_project) / "userwidgets" / folder, dirs_exist_ok=True)
    lib.register(cat)
    comp_tree = first
    made = place_attrs(nodes[0], boxes, bp_range)
    h0, w0 = made.get("h", "100dp"), made.get("w", "100%")
    m = lib.meta()
    m["components"][folder] = {"name": name, "spec": format_spec(form), "widgets": size(first), "from": root.id,
                               "h": h0 if str(h0).endswith("dp") else "100dp", "w": w0}
    lib.write_meta(m)
    ops, inst = _instance_ops(nodes, folder, comp_tree, root, boxes, bp_range, name)
    return ops, {"folder": folder, "name": name, "instances": inst, "widgets": size(first)}


def use_component(folder, ids, root, comps, boxes, bp_range):
    c = comps.get(folder)
    if not c or not c["tree"]:
        raise ValueError(f"No component {folder}.")
    idx = tree_index(root)
    nodes = [idx[i][0] for i in ids if i in idx]
    tree = c["tree"]
    for n in nodes:
        if not fits(tree, n):
            raise ValueError(f"{n.id} is not built like {folder.split('.')[-1]}.")
    ops, inst = _instance_ops(nodes, folder, tree, root, boxes, bp_range, folder.split(".")[-1])
    return ops, {"folder": folder, "instances": inst}


def insert_ops(folder, comps, root, parent, after=None):
    """A new instance of a component in a panel, at the size it was made at (project components: 100% wide, its meta or 100dp tall)."""
    c = comps[folder]
    h = (c.get("meta") or {}).get("h") or "100dp"
    w = (c.get("meta") or {}).get("w") or "100%"
    cls = folder.split(".")[-1]
    iid = _unique(cls[0].lower() + cls[1:], set(tree_index(root)))
    op = {"op": "add", "type": "component", "id": iid, "parent": parent, "attrs": {"ref": folder, "w": w, "h": h}}
    if after:
        op["after"] = after
    return [op], iid


def make_segment(name, ids, root, cat, lib, canvas_project, templates, boxes, bp_range, project):
    """One Segment in place of 3+ copies one under another: a row template from the first, one data row per copy."""
    if not NAME.match(name or ""):
        raise ValueError("A list name is 3 to 40 letters and digits, starting with a letter.")
    idx = tree_index(root)
    nodes = [idx[i][0] for i in ids if i in idx]
    if len(nodes) < 2 or any(shape(n) != shape(nodes[0]) or not close(nodes[0], n) for n in nodes[1:]):
        raise ValueError("A list needs 2 or more panels built the same way.")
    parent = idx[nodes[0].id][1]
    order = [c.id for c in parent.children]
    if any(idx[n.id][1] is not parent for n in nodes):
        raise ValueError("The rows of a list must sit in the same panel.")
    nodes.sort(key=lambda n: order.index(n.id))
    pos = [order.index(n.id) for n in nodes]
    if pos != list(range(pos[0], pos[0] + len(nodes))) or parent.attrs.get("layout") != "vertical":
        raise ValueError("The rows of a list must be one under another, with nothing between them.")
    if any(v is False for n in nodes for k, v in n.attrs.items() if _base(k) == "visible"):
        raise ValueError("Some rows are hidden on a breakpoint; a list shows the same rows everywhere.")
    taken_t = {t["root"] for t in cat.templates.values()} | {k.split("/")[-1] for k in cat.templates}
    ctl_dir = pathlib.Path(project) / "controllers" / "desktop"
    file = _unique(f"seg{name}", taken_t | {p.name for p in (lib.dir / "templates" / "desktop" / "segments").glob("*.sm")})
    row = _unique(f"flx{name}Row", taken_t | {p.name[:-10] for p in ctl_dir.glob("*Controller")})
    gap = nodes[1].attrs.get("top", "0dp") if len(nodes) > 1 else "0dp"
    gap_dp = float(gap[:-2]) if isinstance(gap, str) and gap.endswith("dp") else 0.0

    def row_h(widths):
        got = [boxes[str(w)][n.id]["box"][3] - boxes[str(w)][n.id]["box"][1] for n in nodes for w in widths if n.id in boxes.get(str(w), {})]
        return max(got) if got else None

    hs = {"b1": row_h([1366]), "b2": row_h(bp_range["b2"]), "b3": row_h(bp_range["b3"])}
    if hs["b1"] is None:
        raise ValueError("The rows could not be measured on the canvas.")
    for bp in ("b2", "b3"):
        hs[bp] = hs[bp] or hs["b1"]
    body = neutral_ids(copy.deepcopy(nodes[0]))
    body.id = _unique(f"flx{name}", {row} | {n.id for n in _walk(body)})
    body.attrs["top"] = "0dp"
    body.attrs["h"] = f"{round(hs['b1'])}dp"
    for bp in ("b2", "b3"):
        body.attrs[f"{bp}.h"] = f"{round(hs[bp])}dp"
        body.attrs.pop(f"{bp}.top", None)
    wrap = Node("flex", row, attrs={"layout": "free", "w": "100%", "h": f"{round(hs['b1'] + gap_dp)}dp", "top": "0dp", "left": "0dp",
                                    "b2.h": f"{round(hs['b2'] + gap_dp)}dp", "b3.h": f"{round(hs['b3'] + gap_dp)}dp"},
                children=[body])
    form = Node("form", file, children=[wrap])
    widgets = _generate(form, cat, templates)
    gen_form = widgets.pop(file)
    wrapper = {**copy.deepcopy(SEG_WRAPPER), "id": file, "kuid": new_kuid(), "children": [row]}
    if gen_form.get("_skin_"):
        wrapper["_skin_"] = gen_form["_skin_"]
    widgets[row].update({"isTemplate": True, "containerId": True,
                         "controllerInfo": {"default": {"channel": "desktop", "fileType": "js", "name": f"{row}Controller"}}})
    sm = lib.dir / "templates" / "desktop" / "segments" / f"{file}.sm"
    if sm.exists():
        shutil.rmtree(sm)
    sm.mkdir(parents=True)
    write_json(sm / f"{file}.json", wrapper)
    for wid, w in widgets.items():
        w["pf"] = file
        write_json(sm / f"{wid}.json", w)
    ctl = lib.dir / "controllers" / "desktop" / f"{row}Controller"
    ctl.mkdir(parents=True, exist_ok=True)
    (ctl / f"{row}Controller.js").write_text(CONTROLLER, encoding="utf-8")
    (ctl / f"{row}ControllerActions.js").write_text(ACTIONS, encoding="utf-8")
    for sub in (sm, ctl):
        shutil.copytree(sub, pathlib.Path(canvas_project) / sub.relative_to(lib.dir), dirs_exist_ok=True)
    lib.register(cat)
    # one data row per copy: words for labels and buttons, pictures for images (Visualizer's two segment data kinds)
    data = []
    for n in nodes:
        rec = {}
        for c, x in _pairs(body, n):
            if c.type in ("label", "button", "richtext") and isinstance(x.attrs.get("text"), str):
                rec[c.id] = {"@class": "com.viz.ide.model.segment.SimpleTextSegmentData", "text": x.attrs["text"]}
            elif c.type == "image" and isinstance(x.attrs.get("src"), str):
                rec[c.id] = {"@class": "com.viz.ide.model.segment.ImageSegmentData", "src": x.attrs["src"]}
        data.append(rec)
    datamap = {w: w for w in widgets}
    sid = _unique(f"seg{name}", set(tree_index(root)))
    total = {bp: round(len(nodes) * (hs[bp] + gap_dp)) for bp in hs}
    attrs = {"template": row, "x._data_": data, "datamap": datamap, "w": "100%", "left": "0dp",
             "top": nodes[0].attrs.get("top", "0dp"), "h": f"{total['b1']}dp", "sep": False,
             "b1.h": f"{total['b1']}dp", "b2.h": f"{total['b2']}dp", "b3.h": f"{total['b3']}dp"}
    ops = [{"op": "add", "type": "segment", "id": sid, "parent": parent.id, "after": nodes[0].id, "attrs": attrs}]
    ops += [{"op": "remove", "id": n.id} for n in nodes]
    m = lib.meta()
    m["segments"][file] = {"name": name, "root": row, "spec": format_spec(form), "rows": len(nodes), "from": root.id}
    lib.write_meta(m)
    return ops, {"template": file, "row": row, "segment": sid, "rows": len(nodes)}
