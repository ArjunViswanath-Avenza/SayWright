"""Fast path: turn common spoken commands into ops without the model.

Returns {"kind": "ops", "ops": [...]} | {"kind": "undo"} | {"kind": "select", "id"} |
        {"kind": "new_form", "id"} | {"kind": "export"} | None (not understood -> model).
"""
import re

from .ops import index

TYPE_WORDS = [  # longest phrases first
    ("text area", "textarea"), ("multi line text", "textarea"), ("multiline text", "textarea"),
    ("text box", "textbox"), ("textbox", "textbox"), ("text field", "textbox"), ("input field", "textbox"),
    ("input", "textbox"), ("field", "textbox"),
    ("drop down", "listbox"), ("dropdown", "listbox"), ("list box", "listbox"), ("listbox", "listbox"),
    ("select box", "listbox"), ("picker", "listbox"),
    ("date picker", "calendar"), ("calendar", "calendar"), ("date field", "calendar"),
    ("button", "button"),
    ("heading", "label"), ("title", "label"), ("label", "label"), ("text", "label"), ("caption", "label"),
    ("image", "image"), ("icon", "image"), ("picture", "image"), ("logo", "image"),
    ("container", "flex"), ("section", "flex"), ("panel", "flex"), ("group", "flex"), ("row", "flex"),
    ("column", "flex"), ("flex", "flex"), ("box", "flex"),
    ("segment", "segment"), ("list", "segment"), ("table", "segment"),
    ("component", "component"),
]
_TYPES_RE = "|".join(re.escape(p) for p, _ in TYPE_WORDS)
TYPE_OF = dict(TYPE_WORDS)
STOP = {"the", "a", "an", "this", "that", "field", "box", "button", "label", "text", "one", "widget",
        "in", "to", "of", "for", "on", "at", "and", "or", "with", "your", "my"}
ARTICLE = r"(?:the |a |an |my )?"


def clean(utterance):
    """Tidy spacing and end punctuation; keep the speaker's casing for texts."""
    s = utterance.strip()
    s = re.sub(r"[“”\"]", '"', s)
    s = re.sub(r"[.!?,;]+$", "", s)
    return re.sub(r"\s+", " ", s)


def resolve(phrase, root, selected=None, last=None):
    """Widget id for a spoken reference, or None."""
    phrase = phrase.strip().strip('"').strip().lower()
    if phrase in ("it", "this", "that", "this one", "that one", "the selected one", "selected"):
        return selected or last
    idx = index(root)
    squashed = re.sub(r"[^a-z0-9]", "", phrase)
    for wid in idx:
        if wid.lower() == squashed:
            return wid
    want_type = next((TYPE_OF[p] for p, _ in TYPE_WORDS if re.search(rf"\b{re.escape(p)}\b", phrase)), None)
    words = [w for w in re.findall(r"[a-z0-9]+", phrase) if w not in STOP and w not in TYPE_OF]
    best, best_score = None, 0
    for wid, (node, _p) in idx.items():
        if node.type == "form" and "form" not in phrase:
            continue                    # never pick the form itself by accident ("log in" vs frmLogin)
        hay = " ".join([wid.lower(), *(str(node.attrs.get(k, "")).lower() for k in ("text", "placeholder", "ref"))])
        hay_words = set(re.findall(r"[a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", wid).lower() + " " + hay))
        # whole words count fully; a word only found inside a longer one counts a little
        score = sum(1 if w in hay_words else 0.3 if w in hay else 0 for w in words)
        if want_type and node.type == want_type:
            score += 0.5
        if score > best_score:
            best, best_score = wid, score
    if best_score >= 1:
        return best
    if want_type and not words:
        # "the heading", "the section": the last touched widget of that type, else the first one.
        if last in idx and idx[last][0].type == want_type:
            return last
        return next((wid for wid, (n, _p) in idx.items() if n.type == want_type and n.id != "flxMain"), None)
    return None


def _title(s):
    s = s.strip().strip('"').strip()
    return s[:1].upper() + s[1:] if s else s


def _full(pattern, s):
    return re.fullmatch(pattern, s, re.I)


def _find(pattern, s):
    return re.search(pattern, s, re.I)


FILLER = re.compile(r"^(?:(?:okay|ok|right|alright|now|so|please|hey|um|uh|and)[,.]?\s+"
                    r"|(?:can|could|would) you (?:please )?|i (?:want|would like|need) (?:you )?to |let'?s )", re.I)
MENTION = re.compile(r"(?:we have|there is|there's|you see|look at|see|about)\s+(?:the |a |an |this |that )?(.+?)"
                     r"(?:,?\s*right)?$", re.I)


COMMAND_START = re.compile(r"(?:so\s+|and\s+|then\s+)?(?:add|create|insert|put|place|make|set|turn|change|update|modify|"
                           r"rewrite|edit|rename|move|take|keep|bring|remove|delete|hide|show|select|undo|save|"
                           r"export|new|give|split|align|style|start)\b", re.I)


def split_preamble(s):
    """'We have the X section, right? So modify it to Y' -> ('We have the X section, right', 'modify it to Y')."""
    def strip_filler(text):
        while True:
            stripped = FILLER.sub("", text, count=1)
            if stripped == text:
                return text
            text = stripped

    # Split at the LAST sentence break whose remainder starts like a command, so text that merely
    # contains "?" ("saying Forgot Password? in the row") stays one sentence.
    for m in reversed(list(re.finditer(r"(?<=[?.!])\s+|,\s*so\s+", s, flags=re.I))):
        rest = strip_filler(s[m.end():].strip())
        if COMMAND_START.match(rest):
            return s[:m.start()].strip(" ,.?!"), rest
    return "", strip_filler(s.strip())


def match_component(words, components):
    """'sign in header' -> 'com.avenza.common.SignInHeader': best overlap with the component's class-name words."""
    # typed class names split like the component's own: "ProductCard" -> product, card
    q = set(w.lower() for w in re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", words)) - {"the", "a", "an", "component", "common"}
    best, best_score = None, 0.0
    joined = "".join(re.findall(r"[a-z0-9]+", words.lower())).replace("component", "").removeprefix("the")
    for name in components or []:
        cls = name.split(".")[-1]
        if joined and joined == cls.lower():     # "continue back" -> continueback (an all-lowercase class name)
            return name
        c = set(w.lower() for w in re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", cls))
        if q and c:
            score = len(q & c) / max(len(q), len(c))
            if score > best_score:
                best, best_score = name, score
    return best if best_score >= 0.5 else None


CONTAINERS = ("flex", "scrollflex")


def _last_clause(words, tail):
    """The last '<word> [the] <phrase>' in tail, running to its end: (start, phrase) or None."""
    found = None
    # the leading space is a lookbehind, not consumed, so "LOG IN in main" still sees its last " in "
    for m in re.finditer(rf"(?<=\s)(?:{words})\s+(?:the |a |an |my )?", tail, re.I):
        found = (m.start(), tail[m.end():].strip(" ,.?!"))
    return found if found and found[1] else None


def parse(utterance, root, selected=None, last=None, components=None):
    preamble, s = split_preamble(clean(utterance))
    if preamble:
        # A widget named in the lead-in ("we have the X section, right?") is what "it" means next.
        m = MENTION.search(preamble)
        mentioned = resolve(m.group(1), root, selected, last) if m else None
        if mentioned:
            selected = last = mentioned
    ref = lambda p: resolve(p, root, selected, last)  # noqa: E731

    if _full(r"(undo|undo that|go back|revert|revert that)", s):
        return {"kind": "undo"}
    if _full(r"(save|export|save the form|export (the form )?to visualizer|save to visualizer)", s):
        return {"kind": "export"}
    m = _full(r"(?:new|create a new|start a new|create) form(?: called| named)? (.+)", s)
    if m:
        name = "frm" + "".join(w.capitalize() for w in re.findall(r"[a-z0-9]+", m.group(1).lower()) if w != "frm")
        return {"kind": "new_form", "id": name}
    m = _full(rf"select {ARTICLE}(.+)", s)
    if m and ref(m.group(1)):
        return {"kind": "select", "id": ref(m.group(1))}

    m = _full(rf"(add|create|insert|put|place) {ARTICLE}(?:(.+?) )??({_TYPES_RE})\b(.*)", s)
    if m and m.group(1).lower() in ("put", "place") and m.group(2):
        # "put the register button below …" names a widget that exists: that is a move (patterns.py), not an add
        existing = ref(f"{m.group(2)} {m.group(3)}")
        if existing and m.group(2).lower() in " ".join(str(v).lower() for v in index(root)[existing][0].attrs.values()) + existing.lower():
            return None
    if m:
        qualifier, tword, rest = (m.group(2) or "").strip(), m.group(3).lower(), m.group(4)
        wtype = TYPE_OF[tword]
        attrs, op = {}, {"op": "add", "type": wtype}
        if wtype == "flex":
            op["hint"] = tword
        if tword in ("heading", "title"):
            attrs["skin"] = "role:heading"
        if tword == "row":
            attrs["layout"] = "horizontal"
        if tword == "column":
            attrs["layout"] = "vertical"
        # Placement clauses ("in the row", "below the email field", "at the very top") are read from the END
        # of the sentence, and only when they name something real. Otherwise the words stay part of the
        # text, so "saying Sign in to access your account" and "saying LOG IN" keep their "in".
        idx = index(root)
        tail = rest
        while True:
            top = _find(r"\s+(?:at|to) the (?:very )?(?:top|start|beginning)(?: of (?:the )?(.+?))?\s*$", tail)
            if top and "after" not in op:
                where = (top.group(1) or "").strip()
                target = ref(where) if where and where.lower() not in ("form", "page", "screen") else None
                if not where or where.lower() in ("form", "page", "screen") or (target and idx[target][0].type in CONTAINERS):
                    main = next((c for c in root.children if c.type in CONTAINERS), root)
                    op["parent"], op["after"] = target or main.id, None
                    tail = tail[:top.start()]
                    continue
            clause = _last_clause(r"in|inside|into", tail)
            if clause and "parent" not in op:
                target = ref(clause[1])
                if target and idx[target][0].type in CONTAINERS:
                    op["parent"] = target
                    tail = tail[:clause[0]]
                    continue
            clause = _last_clause(r"under|below|after", tail)
            if clause and "after" not in op:
                target = ref(clause[1])
                # "below X" when X sits in a horizontal row means below the whole row, not beside X
                while target and idx[target][1] is not None and idx[target][1].attrs.get("layout") == "horizontal" \
                        and idx[target][1].id != root.id and not re.match(r"after\b", tail[clause[0]:].strip()):
                    target = idx[target][1].id
                if target and idx[target][1] is not None:
                    op["after"] = target
                    op.setdefault("parent", idx[target][1].id)
                    tail = tail[:clause[0]]
                    continue
            break
        tm = _find(r"\b(?:called|named|labelled|labeled|saying|that says|with (?:the )?text|with label|titled|reading)\s+(.+?)(?= with placeholder\b|$)", tail)
        if tm:
            attrs["text"] = _title(tm.group(1))
        pm = _find(r"\bwith placeholder\s+(.+?)(?= for\b|$)", tail)
        if pm:
            attrs["placeholder"] = _title(pm.group(1))
        fm = None if tm else _find(r"\bfor\s+(.+?)(?= with placeholder\b|$)", tail)
        if wtype == "image" and fm:
            op["hint"] = re.sub(r"^(?:the|a|an)\s+", "", fm.group(1).strip(), flags=re.I)   # "for the logo" -> imgLogo
        subject = qualifier or (fm.group(1) if fm else "")
        if wtype in ("textbox", "textarea", "listbox", "calendar"):
            if "password" in subject.lower():
                attrs["secure"] = True
            if subject and "placeholder" not in attrs:
                attrs["placeholder"] = ("Enter " if wtype in ("textbox", "textarea") else "Select ") + subject.replace("password", "password").strip()
        elif wtype in ("label", "button") and "text" not in attrs:
            if not subject:
                return None  # a label or button needs words: let the model ask/guess
            attrs["text"] = _title(subject)
        elif wtype == "component":
            name = match_component(qualifier or subject or rest, components)
            if not name:
                return None  # unknown component wording: model path
            attrs["ref"] = name
        op["attrs"] = attrs
        return {"kind": "ops", "ops": [op]}

    m = _full(rf"(?:change|set|update|make) {ARTICLE}(?:text|label|caption|title|wording) (?:of|on) (.+?) to (?:say |read )?(.+)", s) \
        or _full(r"(?:change|make) (.+?) (?:say|read) (.+)", s)
    if m and ref(m.group(1)):
        return {"kind": "ops", "ops": [{"op": "set", "id": ref(m.group(1)), "attrs": {"text": _title(m.group(2))}}]}
    # "change the text to …", "set its text to …", "change the wording of this to …": the widget that is selected.
    # Without this, "the text" was read as a widget reference ("text" = label) and changed the form's first label.
    m = _full(r"(?:change|set|update|make|edit|replace|modify) (?:the |its |this |that |the selected )?"
              r"(?:text|label|caption|title|wording|words|copy)(?: (?:of|on|for) (?:it|this|that|this one|that one))?"
              r" (?:to|as|into|with) (?:say |read |be )?(.+)", s)
    if m and (selected or last) in index(root):
        node = index(root)[selected or last][0]
        key = "placeholder" if node.type in ("textbox", "textarea", "listbox") else "text"
        if node.type in ("label", "button", "richtext", "textbox", "textarea", "listbox"):
            return {"kind": "ops", "ops": [{"op": "set", "id": selected or last, "attrs": {key: _title(m.group(1))}}]}
    m = _full(rf"(?:change|set|update) {ARTICLE}placeholder (?:of|on|for) (.+?) to (.+)", s)
    if m and ref(m.group(1)):
        return {"kind": "ops", "ops": [{"op": "set", "id": ref(m.group(1)), "attrs": {"placeholder": _title(m.group(2))}}]}
    m = _full(rf"(?:delete|remove) {ARTICLE}(.+)", s)
    if m and ref(m.group(1)):
        return {"kind": "ops", "ops": [{"op": "remove", "id": ref(m.group(1))}]}
    m = _full(rf"(hide|show) {ARTICLE}(.+)", s)
    if m and ref(m.group(2)):
        return {"kind": "ops", "ops": [{"op": "set", "id": ref(m.group(2)), "attrs": {"visible": m.group(1).lower() == "show"}}]}
    m = _full(rf"(?:make|set|turn) {ARTICLE}(.+?) (?:into )?(?:a )?(horizontal|vertical|row|column|free)(?: layout)?", s)
    if m and ref(m.group(1)):
        lay = {"row": "horizontal", "column": "vertical"}.get(m.group(2).lower(), m.group(2).lower())
        return {"kind": "ops", "ops": [{"op": "set", "id": ref(m.group(1)), "attrs": {"layout": lay}}]}
    m = _full(rf"(?:make|set) {ARTICLE}(width|height) of (.+?) (?:to )?(\d+(?:\.\d+)?) ?(percent|%|dp|pixels|px)", s) \
        or _full(rf"(?:make|set) {ARTICLE}(.+?) (width|height) (?:to )?(\d+(?:\.\d+)?) ?(percent|%|dp|pixels|px)", s)
    if m:
        a, b = m.group(1), m.group(2)
        dim, target = (a.lower(), b) if a.lower() in ("width", "height") else (b.lower(), a)
        unit = {"percent": "%", "%": "%", "pixels": "dp", "px": "dp"}.get(m.group(4).lower(), m.group(4).lower())
        if ref(target):
            return {"kind": "ops", "ops": [{"op": "set", "id": ref(target), "attrs": {dim[0]: f"{m.group(3)}{unit}"}}]}
    m = _full(rf"move {ARTICLE}(.+?) (?:to the top|to the start)(?: of (.+))?", s)
    if m and ref(m.group(1)):
        op = {"op": "move", "id": ref(m.group(1)), "after": None}
        if m.group(2) and ref(m.group(2)):
            op["parent"] = ref(m.group(2))
        return {"kind": "ops", "ops": [op]}
    m = _full(rf"move {ARTICLE}(.+?) (?:below|after|under) {ARTICLE}(.+)", s)
    if m and ref(m.group(1)) and ref(m.group(2)):
        after = ref(m.group(2))
        return {"kind": "ops", "ops": [{"op": "move", "id": ref(m.group(1)), "parent": index(root)[after][1].id, "after": after}]}
    m = _full(rf"move {ARTICLE}(.+?) (?:in|into|inside) {ARTICLE}(.+)", s)
    if m and ref(m.group(1)) and ref(m.group(2)):
        return {"kind": "ops", "ops": [{"op": "move", "id": ref(m.group(1)), "parent": ref(m.group(2))}]}
    m = _full(rf"rename {ARTICLE}(.+?) id to ([a-z][a-z0-9_]+)", s)
    if m and ref(m.group(1)):
        return {"kind": "ops", "ops": [{"op": "rename", "id": ref(m.group(1)), "to": m.group(2)}]}
    m = _full(rf"(?:make|set|turn|style) {ARTICLE}(.+?) (?:as |into |to )?(?:a |an |the )?(heading|title|subheading|sub heading|body|body text|normal text|description)(?: style| text)?", s)
    if m and ref(m.group(1)):
        role = {"title": "heading", "sub heading": "subheading", "body text": "body", "normal text": "body",
                "description": "body"}.get(m.group(2).lower(), m.group(2).lower())
        return {"kind": "ops", "ops": [{"op": "set", "id": ref(m.group(1)), "attrs": {"skin": f"role:{role}"}}]}
    # General wording change: "modify it to …", "change the continue button to Next", "update the email field to Work email".
    m = _full(rf"(?:modify|change|update|rewrite|edit|rename|make) {ARTICLE}(.+?) (?:to|into) (?:say |read |be )?(.+)", s)
    if m and ref(m.group(1)):
        wid = ref(m.group(1))
        node = index(root)[wid][0]
        if node.type in ("label", "button", "richtext"):
            return {"kind": "ops", "ops": [{"op": "set", "id": wid, "attrs": {"text": _title(m.group(2))}}]}
        if node.type in ("textbox", "textarea", "listbox"):
            return {"kind": "ops", "ops": [{"op": "set", "id": wid, "attrs": {"placeholder": _title(m.group(2))}}]}
    return None
