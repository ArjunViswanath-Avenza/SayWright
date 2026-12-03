"""Validator: check a Form Spec against the grammar and the target project.

Every issue names a line and says what to change, so the message can go back
to the model verbatim on a retry. Errors stop generation; warnings do not.
"""
import re
from dataclasses import dataclass

from .attrs import BY_SPEC, LAYOUT_CODES, RESP_BY_SPEC
from .knowledge import allowed_attrs
from .spec import DELETE, WTYPE_OF, SpecError, parse_spec

ID = re.compile(r"[A-Za-z_][A-Za-z0-9_]*$")
DIM = re.compile(r"-?\d+(\.\d+)?(dp|px|%)?$")  # real files also hold unitless "0"
BP = re.compile(r"(b\d+)(?:\.(.+))?$")
KUID = re.compile(r"[a-z][0-9a-f]{31}$")
CONTAINERS = {"form", "flex", "scrollflex"}
PREFIX = {
    "flex": ("flx",), "scrollflex": ("flx",), "label": ("lbl",), "richtext": ("rtx", "rch", "lbl"),
    "button": ("btn",), "image": ("img",), "textbox": ("tbx", "txt"), "textarea": ("txa", "tbx", "txt"),
    "listbox": ("lst", "lbx", "lb"), "calendar": ("cal",), "segment": ("seg",), "form": ("frm",),
}
DIM_ATTRS = {"w", "h", "top", "left", "right", "bottom", "cx", "cy", "minw", "minh", "maxw", "maxh"}
BOOL_ATTRS = {"visible", "clip", "secure", "padpx", "sep", "scroll"}
INT_ATTRS = {"align", "wrap", "autogrow", "z", "scale", "maxlen", "master"}
SKIN_ATTRS = {"skin", "fskin", "hskin", "pskin", "rowskin", "rowfskin", "hdrskin", "titleskin"}


@dataclass
class Issue:
    line: int
    level: str   # "error" | "warning"
    message: str

    def __str__(self):
        return f"line {self.line}: {self.level}: {self.message}"


def _check_value(node, key, val, cat, issues):
    def err(msg):
        issues.append(Issue(node.line, "error", f"{node.id}.{key}: {msg}"))

    if val is DELETE:
        return
    if key in DIM_ATTRS:
        if not (isinstance(val, str) and (DIM.match(val) or val in ("preferred", "unset", "") or val.startswith("raw:"))):
            err(f"'{val}' is not a size; use e.g. 10dp, 50%, preferred")
    elif key == "layout":
        if val not in LAYOUT_CODES and not isinstance(val, int):
            err(f"'{val}' is not a layout; use free, horizontal or vertical")
    elif key in BOOL_ATTRS:
        if not isinstance(val, bool):
            err(f"'{val}' must be true or false")
    elif key in INT_ATTRS:
        if not isinstance(val, int) or isinstance(val, bool):
            err(f"'{val}' must be a whole number")
    elif key in SKIN_ATTRS:
        if not isinstance(val, str) or (val not in cat.skin_by_name and not (KUID.match(val) and val in cat.skins)):
            err(f"skin '{val}' does not exist in this project's theme; pick one from the skin list")
    elif key in ("margin", "pad"):
        if not (isinstance(val, list) and len(val) == 4 and all(isinstance(x, (int, float)) for x in val)):
            err(f"'{val}' must be a list of 4 numbers, e.g. [0,0,0,0]")


def validate_tree(root, cat, channel="desktop", breakpoints=("b1", "b2", "b3"), strict=False):
    """strict=True (for generated Specs): every attribute must exist on that widget type in Visualizer
    (knowledge/visualizer_catalog.json). Round-tripped real forms are checked without it."""
    issues = []
    if root.type != "form":
        issues.append(Issue(root.line, "error", "the first line must be 'form <id>'"))
    seen = {}

    def visit(node, parent):
        add = issues.append
        if node.type not in WTYPE_OF:
            add(Issue(node.line, "error", f"unknown widget type '{node.type}'; use one of {', '.join(sorted(WTYPE_OF))}"))
        if not ID.match(node.id):
            add(Issue(node.line, "error", f"'{node.id}' is not a valid widget id (letters, digits, _; not starting with a digit)"))
        if node.id in seen:
            add(Issue(node.line, "error", f"id '{node.id}' is already used on line {seen[node.id]}; ids must be unique in a form"))
        seen.setdefault(node.id, node.line)
        prefixes = PREFIX.get(node.type)
        if prefixes and not node.id.startswith(prefixes):
            add(Issue(node.line, "warning", f"'{node.id}' should start with {prefixes[0]} for a {node.type}"))
        if node.children and node.type not in CONTAINERS:
            add(Issue(node.line, "error", f"a {node.type} cannot contain widgets; put them in a flex"))

        comp = None
        if node.type == "component":
            ref = node.attrs.get("ref")
            comp = cat.components.get(ref)
            if comp is None:
                add(Issue(node.line, "error", f"component '{ref}' does not exist; pick one from the component list"))
        if node.type == "segment":
            tmpl = node.attrs.get("template")
            if tmpl and cat.template_kuid_for_root(channel, tmpl) is None:
                add(Issue(node.line, "error", f"segment row template '{tmpl}' does not exist in templates/{channel}/segments"))

        for key, val in node.attrs.items():
            allowed = allowed_attrs(node.type) if strict else None
            if allowed is not None and key in BY_SPEC and key not in allowed and val is not DELETE:
                add(Issue(node.line, "error", f"{node.id}.{key}: a {node.type} has no '{key}' in Visualizer"))
            elif key == "layout" and node.type not in CONTAINERS | {"component"} and val is not DELETE:
                add(Issue(node.line, "error", f"{node.id}.layout: only a flex has a layout. To put widgets side by side, "
                                              f"set layout=horizontal on the flex that contains them"))
            elif key in BY_SPEC:
                _check_value(node, key, val, cat, issues)
            elif key == "resp":
                pass
            elif BP.match(key):
                bp, prop = BP.match(key).groups()
                if bp not in breakpoints:
                    add(Issue(node.line, "error", f"breakpoint '{bp}' does not exist; this project has {', '.join(breakpoints)}"))
                if prop and prop not in RESP_BY_SPEC:
                    add(Issue(node.line, "warning", f"{node.id}.{key}: '{prop}' is not a known breakpoint property"))
                elif prop:
                    _check_value(node, prop, val, cat, issues)
            elif key.startswith("set."):
                inner = key[4:].partition(".")[0]
                if node.type != "component":
                    add(Issue(node.line, "error", f"{key} is only allowed on a component"))
                elif comp and inner not in {w["id"] for w in comp["widgets"]}:
                    add(Issue(node.line, "error", f"component '{node.attrs.get('ref')}' has no widget '{inner}'"))
            elif key.startswith("ev."):
                if not (isinstance(val, str) and val.startswith("AS_")):
                    add(Issue(node.line, "error", f"{node.id}.{key}: event bindings name an action sequence, e.g. AS_Button_<id>"))
                else:
                    add(Issue(node.line, "warning", f"{node.id}.{key}: {val} must exist in the form's ControllerActions.js"))
            elif key.startswith("x."):
                add(Issue(node.line, "warning", f"{node.id}.{key}: x.* is for round-trip tests, not generated forms"))
            else:
                add(Issue(node.line, "error", f"unknown attribute '{key}' on {node.type} '{node.id}'"))

        for c in node.children:
            visit(c, node)

    visit(root, None)
    return issues


def validate_text(text, cat, channel="desktop", strict=False):
    """Parse and validate Spec text. Returns (tree or None, issues)."""
    try:
        root = parse_spec(text)
    except SpecError as e:
        return None, [Issue(int(m.group(1)) if (m := re.match(r"line (\d+)", str(e))) else 0, "error", str(e))]
    return root, validate_tree(root, cat, channel, strict=strict)


def feedback(issues):
    """The errors as one message for the model."""
    errs = [i for i in issues if i.level == "error"]
    return "\n".join(str(i) for i in errs)
