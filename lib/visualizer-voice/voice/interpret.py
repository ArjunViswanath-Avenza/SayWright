"""Model path: a command the rules did not understand -> ops, via the local Ollama model."""
import json
import os
import re
import time
import urllib.request

from vcp.knowledge import allowed_attrs

from .ops import OpError, apply, index, outline

MODEL = os.environ.get("VOICE_MODEL", "qwen3:8b")
OLLAMA = "http://127.0.0.1:11434/api/chat"
TIMEOUT = int(os.environ.get("VOICE_MODEL_TIMEOUT", "240"))   # seconds; a hung call must not hang the app

SYSTEM = """You turn a spoken command into edit operations on a Temenos Quantum Visualizer form.
Reply with one JSON object: {"ops": [...], "say": "<short confirmation, or a question if the command is unclear>"}.
If the command is unclear or not about the form, return {"ops": [], "say": "<question>"}.

Operations:
{"op":"add","type":T,"id":ID?,"parent":ID?,"after":ID|null?,"attrs":{...}}   (no parent = the selected container; after null = first, no after = last)
{"op":"set","id":ID,"attrs":{...}}        (attr value null removes it)
{"op":"remove","id":ID}
{"op":"move","id":ID,"parent":ID?,"after":ID|null}   (after null = first)
{"op":"rename","id":ID,"to":NEWID}
Types T: flex (container), label, button, textbox, listbox (dropdown), calendar, image, segment, component.
Only flex can contain widgets. Ids: prefix flx, lbl, btn, tbx, lst, cal, img, seg + CamelCase words.
Attrs (no others exist): text, placeholder, layout, w, h (e.g. 50%, 40dp, preferred), top, left,
visible (true|false), secure (true for passwords), ref (component name, only from the list), src (image file),
skin (a style: heading, subheading, body, button, input).
Layout rules, as in Visualizer:
- layout (vertical|horizontal|free) is set ONLY on a flex. It arranges that flex's children.
- To put widgets side by side: they must share a flex with layout=horizontal. If they do not, add one and move them in.
- In a horizontal flex, the gap before a widget is its "left" (e.g. left=2%); in a vertical flex, the space above it is its "top".
- Widths in a horizontal flex should add up to 100% or less including the gaps.
- Horizontal flexes do not wrap. To change a row on one screen size, set that size's layout: "b2." is tablet, "b3." is mobile,
  e.g. "b3.layout":"vertical", "b3.w":"100%", "b3.left":"0dp", "b3.visible":false. Without a prefix a value applies to all sizes.
- Use % widths for containers and paragraphs, dp for buttons and icons. "right" works only without "left".
Use the widget ids that exist in the form; never invent a parent.
Attributes each widget type has in Visualizer:
{type_attrs}"""

# The prompt as it was before the knowledge work (2026-10-30 morning), kept for the evaluation.
BASELINE_SYSTEM = """You turn a spoken command into edit operations on a Temenos Quantum Visualizer form.
Reply with one JSON object: {"ops": [...], "say": "<short confirmation, or a question if the command is unclear>"}.
If the command is unclear or not about the form, return {"ops": [], "say": "<question>"}.

Operations:
{"op":"add","type":T,"id":ID?,"parent":ID?,"after":ID?,"attrs":{...}}   (no parent = the selected container)
{"op":"set","id":ID,"attrs":{...}}        (attr value null removes it)
{"op":"remove","id":ID}
{"op":"move","id":ID,"parent":ID?,"after":ID|null}   (after null = first)
{"op":"rename","id":ID,"to":NEWID}
Types T: flex (container), label, button, textbox, listbox (dropdown), calendar, image, segment, component.
Only flex can contain widgets. Ids: prefix flx, lbl, btn, tbx, lst, cal, img, seg + CamelCase words.
Attrs: text, placeholder, layout (vertical|horizontal|free), w, h (e.g. 50%, 40dp, preferred),
visible (true|false), secure (true for passwords), ref (component name, only from the list), src (image file).
Use the widget ids that exist in the form; never invent a parent."""

EXAMPLES = [
    ("Form:\nform frmA\n  flex flxMain layout=\"vertical\"\n    label lblTitle text=\"Welcome\"\nSelected: none\n"
     "Command: put two buttons side by side at the bottom, OK and cancel",
     '{"ops":[{"op":"add","type":"flex","id":"flxButtons","parent":"flxMain","attrs":{"layout":"horizontal"}},'
     '{"op":"add","type":"button","id":"btnOk","parent":"flxButtons","attrs":{"text":"OK"}},'
     '{"op":"add","type":"button","id":"btnCancel","parent":"flxButtons","attrs":{"text":"Cancel"}}],'
     '"say":"Added OK and Cancel buttons in a row."}'),
    ("Form:\nform frmA\n  flex flxMain layout=\"vertical\"\n    textbox tbxName placeholder=\"Name\"\nSelected: tbxName\n"
     "Command: make it half as wide and call it customer name instead",
     '{"ops":[{"op":"set","id":"tbxName","attrs":{"w":"50%","placeholder":"Customer name"}}],'
     '"say":"tbxName is now 50% wide with placeholder Customer name."}'),
]


def _type_attrs_text():
    """Per-type attribute lists from the Visualizer catalog, limited to what voice edits use."""
    lines = []
    for t in ("flex", "label", "button", "textbox", "listbox", "calendar", "image", "segment", "component"):
        allowed = allowed_attrs(t)
        if allowed:
            lines.append(f"  {t}: " + ", ".join(sorted(KNOWN_ATTRS & (allowed | {"skin"}))))
    return "\n".join(lines)


def schema():
    """JSON schema for Ollama structured output: only real operations, widget types and attribute names."""
    value = {"type": ["string", "number", "boolean", "null", "array"]}
    op = {"type": "object", "additionalProperties": False, "required": ["op"],
          "properties": {"op": {"enum": ["add", "set", "remove", "move", "rename"]},
                         "type": {"enum": ["flex", "label", "button", "textbox", "listbox", "calendar", "image",
                                           "segment", "component"]},
                         "id": {"type": "string"}, "parent": {"type": ["string", "null"]},
                         "after": {"type": ["string", "null"]}, "to": {"type": "string"},
                         "attrs": {"type": "object", "additionalProperties": False,
                                   "properties": {k: value for k in sorted(KNOWN_ATTRS)}}}}
    return {"type": "object", "additionalProperties": False, "required": ["ops", "say"],
            "properties": {"ops": {"type": "array", "items": op}, "say": {"type": "string"}}}


def _chat(messages, fmt=None):
    body = json.dumps({"model": MODEL, "messages": messages, "stream": False, "think": False, "format": fmt or schema(),
                       "options": {"num_ctx": 4096, "temperature": 0}}).encode("utf-8")
    req = urllib.request.Request(OLLAMA, data=body, headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        out = json.loads(r.read().decode("utf-8"))
    stats = {"model": MODEL, "wall_s": round(time.time() - t0, 1), "prompt_tokens": out.get("prompt_eval_count", 0),
             "output_tokens": out.get("eval_count", 0)}
    return out["message"]["content"], stats


KNOWN_ATTRS = {"text", "placeholder", "layout", "w", "h", "top", "left", "right", "bottom", "cx", "cy",
               "visible", "secure", "ref", "src", "items", "template", "skin", "autogrow"}
CONTAINERS = {"form", "flex", "scrollflex"}


# Attributes Visualizer can hold per breakpoint (responsiveData.bN)
SCREEN_ATTRS = {"w", "h", "top", "left", "right", "bottom", "cx", "cy", "minw", "minh", "maxw", "maxh", "skin", "visible", "text", "layout", "align", "pad", "margin", "z"}


def to_screen(ops, command):
    """"on phones only ...": the words say one screen size, so every change applies to that size. Told this in its prompt,
    qwen3:8b still changed all sizes (2026-11-04), so code does it. A size-specific word with no "only" counts too."""
    t = command.lower()
    code = "b3" if re.search(r"\b(?:on|for|in)\s+(?:the\s+|a\s+)?(?:phones?|mobiles?)\b|\bmobile only\b|\bphones? only\b", t) \
        else "b2" if re.search(r"\b(?:on|for|in)\s+(?:the\s+|a\s+)?tablets?\b|\btablet only\b", t) else None
    if not code:
        return ops
    out = []
    for op in ops:
        if isinstance(op, dict) and op.get("op") == "set" and isinstance(op.get("attrs"), dict):
            op = {**op, "attrs": {(f"{code}.{k}" if k in SCREEN_ATTRS else k): v for k, v in op["attrs"].items()}}
        out.append(op)
    return out


def sanitize(ops, root):
    """Fix the model's recurring mistakes before applying, so the logged ops are correct labels.

    - layout on a widget means "arrange these side by side/stacked": it belongs on the parent flex.
    - gap on a flex means space between its children: Visualizer expresses it as each later child's left (or top).
    - other attributes Visualizer forms do not have are dropped.
    Returns (ops, notes)."""
    idx = index(root)
    # ids added earlier in this same op list, with their intended parent
    added = {op.get("id"): op.get("parent") for op in ops if op.get("op") == "add" and op.get("id")}
    out, notes = [], []
    for op in ops:
        attrs = dict(op.get("attrs") or {})
        wid = op.get("id")
        wtype = op.get("type") if op.get("op") == "add" else (idx[wid][0].type if wid in idx else None)
        if "layout" in attrs and wtype not in CONTAINERS:
            layout = attrs.pop("layout")
            # Only a pure "arrange these" edit (layout and nothing else) means the parent's layout.
            # A layout riding along with other changes is noise the model copied, and is dropped.
            parent = added.get(wid) or op.get("parent") or (idx[wid][1].id if wid in idx and idx[wid][1] else None)
            if not attrs and parent and parent in idx and idx[parent][0].type in ("flex", "scrollflex") \
                    and idx[parent][0].attrs.get("layout") != layout:
                out.append({"op": "set", "id": parent, "attrs": {"layout": layout}})
                notes.append(f"layout goes on {parent}")
            if not attrs and op.get("op") == "set":
                continue
        if "gap" in attrs:
            gap = attrs.pop("gap")
            node = idx.get(wid, (None,))[0]
            if node is not None:
                key = "left" if (attrs.get("layout") or node.attrs.get("layout")) == "horizontal" else "top"
                for c in node.children[1:]:
                    out.append({"op": "set", "id": c.id, "attrs": {key: gap}})
                notes.append(f"gap applied as {key} on {node.id}'s children")
        allowed = allowed_attrs(wtype) if wtype else None
        if allowed is not None and wtype not in CONTAINERS:
            for k in [k for k in attrs if k in KNOWN_ATTRS and k not in allowed | {"skin"}]:
                notes.append(f"a {wtype} has no {k}")
                attrs.pop(k)
        dropped = [k for k in attrs if k not in KNOWN_ATTRS]
        for k in dropped:
            attrs.pop(k)
        if dropped:
            notes.append(f"ignored {', '.join(dropped)}")
        if op.get("op") in ("add", "set"):
            if op.get("op") == "set" and not attrs:
                continue
            op = {**op, "attrs": attrs}
        out.append(op)
    # A set produced by sanitizing may duplicate a later explicit one; keep the order (later wins).
    return out, notes


def interpret(command, root, selected, components, tries=1, check=None, resolve=None, examples=None, mode="trained"):
    """mode="trained": catalog attributes, JSON schema, retrieved examples, sanitizing.
    mode="baseline": the original setup (plain JSON, fixed examples only, no sanitizing), for comparison."""
    baseline = mode == "baseline"
    if baseline:
        examples = None
    """Returns (ops, say, stats). Ops are applied to a copy and checked (check(root) -> error text or "");
    any error goes back to the model once."""
    form = outline(root)
    user = (f"Form:\n{form}\nSelected: {selected or 'none'}\n"
            + (f"Components: {', '.join(components)}\n" if components else "")
            + f"Command: {command}")
    system = BASELINE_SYSTEM if baseline else SYSTEM.replace("{type_attrs}", _type_attrs_text())
    messages = [{"role": "system", "content": system}]
    for q, a in EXAMPLES + list(examples or []):
        messages += [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
    messages.append({"role": "user", "content": user})
    all_stats, last_error = [], ""
    for attempt in range(tries + 1):
        try:
            reply, stats = _chat(messages, "json" if baseline else None)
        except OSError as e:   # timeouts and a stopped Ollama are both OSErrors; never crash the request
            slow = isinstance(e, TimeoutError) or "timed out" in str(e)
            return [], ("The local model did not answer within %d s (it slows down a lot when memory is low). "
                        "Try a shorter command, or one of the phrasings under 'Try saying'." % TIMEOUT if slow else
                        f"The local model is not reachable ({e}). Is Ollama running?"), all_stats
        all_stats.append(stats)
        try:
            data = json.loads(reply)
            ops, say = data.get("ops") or [], data.get("say", "")
            ops, notes = (ops, []) if baseline else sanitize(ops, root)
            if not baseline:
                ops = to_screen(ops, command)
            if resolve:
                ops = resolve(ops)
            if notes:
                say = (say + " " if say else "") + "(" + "; ".join(notes) + ")"
            trial = root
            for op in ops:
                trial, _ = apply(trial, op, selected)
            problem = check(trial) if check else ""
            if problem:
                raise OpError(problem)
            return ops, say, all_stats
        except (json.JSONDecodeError, OpError, AttributeError, TypeError, KeyError) as e:
            last_error = str(e)
            messages += [{"role": "assistant", "content": reply},
                         {"role": "user", "content": f"That failed: {e}. Reply with corrected JSON only."}]
    return [], f"Sorry, I could not turn that into a change ({last_error}).", all_stats
