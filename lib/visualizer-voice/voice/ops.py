"""Edit operations on a Form Spec tree. Every command, spoken or typed, becomes a list of these.

  {"op": "add",    "type": "textbox", "id": "tbxEmail"?, "parent": "flxForm"?, "after": "tbxName"?, "attrs": {...}}
                    (no "after" = last; "after": null = first)
  {"op": "set",    "id": "lblTitle", "attrs": {"text": "Sign in", "visible": false}}
  {"op": "remove", "id": "btnBack"}
  {"op": "move",   "id": "btnBack", "parent": "flxButtons"?, "after": "btnNext"?}   (after=null -> first)
  {"op": "rename", "id": "flx1", "to": "flxButtons"}

Missing parent: the selected container, else the parent of the selected widget, else the
form's main flex. Missing id: made from the type prefix and the widget's text.
"""
import copy
import re

from vcp.spec import DELETE, Node

PREFIX = {"flex": "flx", "scrollflex": "flx", "label": "lbl", "richtext": "rtx", "button": "btn",
          "image": "img", "textbox": "tbx", "textarea": "txa", "listbox": "lst", "calendar": "cal",
          "segment": "seg", "component": "cmp"}
CONTAINERS = {"form", "flex", "scrollflex"}
# Defaults that make a new widget look sensible in a vertical stack.
DEFAULTS = {
    "flex": {"layout": "vertical", "w": "100%", "h": "preferred"},
    "label": {"w": "preferred", "h": "preferred"},
    "textbox": {"w": "100%", "h": "40dp"},
    "button": {"w": "150dp", "h": "40dp"},
    "listbox": {"w": "100%", "h": "40dp"},
    "calendar": {"w": "100%", "h": "40dp"},
    "image": {"w": "40dp", "h": "40dp"},
}


class OpError(ValueError):
    pass


def new_form(form_id):
    root = Node("form", form_id)
    root.children.append(Node("flex", "flxMain", attrs={"layout": "vertical", "w": "100%", "h": "100%"}))
    return root


def index(root):
    """{id: (node, parent)}"""
    out = {}

    def visit(n, parent):
        out[n.id] = (n, parent)
        for c in n.children:
            visit(c, n)

    visit(root, None)
    return out


def make_id(root, wtype, attrs, hint=""):
    words = re.findall(r"[A-Za-z0-9]+", str(attrs.get("text") or attrs.get("placeholder") or attrs.get("ref", "").split(".")[-1] or hint))
    if words and words[0].lower() in ("enter", "select", "choose", "pick"):
        words = words[1:]
    stem = "".join(w.capitalize() for w in words[:3]) or "1"
    base = PREFIX.get(wtype, "w") + stem
    taken, n, cand = index(root), 2, base
    while cand in taken:
        cand, n = f"{base}{n}", n + 1
    return cand


def default_parent(root, selected):
    idx = index(root)
    if selected in idx:
        node, parent = idx[selected]
        if node.type in CONTAINERS and node.type != "form":
            return node
        if parent is not None and parent.type != "form":
            return parent
    main = next((c for c in root.children if c.type in CONTAINERS), None)
    return main or root


def apply(root, op, selected=None):
    """Apply one op to a copy of root. Returns (new_root, id of the widget it touched)."""
    root = copy.deepcopy(root)
    idx = index(root)
    kind = op.get("op")

    def need(wid):
        if wid not in idx:
            raise OpError(f"there is no widget '{wid}'")
        return idx[wid]

    if kind == "add":
        wtype = op.get("type")
        if wtype not in PREFIX:
            raise OpError(f"'{wtype}' is not a widget type I can add")
        attrs = {**DEFAULTS.get(wtype, {}), **(op.get("attrs") or {})}
        if wtype not in CONTAINERS and wtype != "component":
            attrs.pop("layout", None)          # only a flex has a layout in Visualizer
        wid = op.get("id") or make_id(root, wtype, attrs, op.get("hint", ""))
        if wid in idx:
            raise OpError(f"id '{wid}' is already used")
        parent = need(op["parent"])[0] if op.get("parent") else default_parent(root, selected)
        if parent.type not in CONTAINERS:
            raise OpError(f"'{parent.id}' is a {parent.type}; only flex containers can hold widgets")
        node = Node(wtype, wid, attrs=attrs)
        _insert(parent, node, op.get("after"), first_if_none="after" in op)   # "after": null = first
        return root, wid

    if kind == "set":
        node, _p = need(op.get("id"))
        for k, v in (op.get("attrs") or {}).items():
            if k == "layout" and node.type not in CONTAINERS and node.type != "component":
                node.attrs.pop("layout", None)  # never store a layout on a widget that cannot have one
                continue
            if v is None:
                node.attrs.pop(k, None)
            else:
                node.attrs[k] = v
        return root, node.id

    if kind == "remove":
        node, parent = need(op.get("id"))
        if parent is None:
            raise OpError("the form itself cannot be removed")
        parent.children.remove(node)
        return root, parent.id

    if kind == "move":
        node, parent = need(op.get("id"))
        if parent is None:
            raise OpError("the form itself cannot be moved")
        target = need(op["parent"])[0] if op.get("parent") else parent
        if target.type not in CONTAINERS:
            raise OpError(f"'{target.id}' cannot hold widgets")
        if target is node or _contains(node, target):
            raise OpError("a widget cannot be moved inside itself")
        parent.children.remove(node)
        _insert(target, node, op.get("after"), first_if_none="after" in op)
        return root, node.id

    if kind == "rename":
        node, _p = need(op.get("id"))
        to = op.get("to", "")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", to):
            raise OpError(f"'{to}' is not a valid id")
        if to in idx:
            raise OpError(f"id '{to}' is already used")
        node.id = to
        return root, to

    raise OpError(f"unknown operation '{kind}'")


def _insert(parent, node, after, first_if_none=False):
    if after:
        ids = [c.id for c in parent.children]
        if after not in ids:
            raise OpError(f"'{after}' is not inside '{parent.id}'")
        parent.children.insert(ids.index(after) + 1, node)
    elif first_if_none:
        parent.children.insert(0, node)
    else:
        parent.children.append(node)


def _contains(node, other):
    return any(c is other or _contains(c, other) for c in node.children)


def to_json(root):
    """Tree as plain JSON for the browser preview."""
    def conv(n):
        return {"type": n.type, "id": n.id,
                "attrs": {k: v for k, v in n.attrs.items() if v is not DELETE},
                "children": [conv(c) for c in n.children]}
    return conv(root)


def outline(root, max_text=40):
    """Compact one-line-per-widget outline for the model prompt."""
    lines = []

    def visit(n, d):
        bits = [f"{n.type} {n.id}"]
        keys = ("layout", "text", "placeholder", "ref") if n.type in CONTAINERS else ("text", "placeholder", "ref")
        for k in keys:
            if k in n.attrs and n.attrs[k] is not DELETE:
                v = str(n.attrs[k])
                bits.append(f'{k}="{v[:max_text]}"')
        lines.append("  " * d + " ".join(bits))
        for c in n.children:
            visit(c, d + 1)

    visit(root, 0)
    return "\n".join(lines)
