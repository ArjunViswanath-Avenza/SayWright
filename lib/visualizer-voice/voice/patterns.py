"""Layout patterns for long, conversational commands that the line-by-line rules cannot parse.

Unlike voice/rules.py (whole-sentence grammar), these look for intent words anywhere in the utterance and
for the widgets it mentions, then build the edit with Visualizer's layout rules:
  side by side / same line / to the right of     -> both widgets in one FLOW_HORIZONTAL flex, left one first
  "48% each with a 2% gap", "50-50", "split it"  -> side by side, widths set, the gap as the right widget's left
  "create a flex (called) flx name ..."          -> that row gets the spoken name
  "X above Y and below Z" / "X below Z"          -> move X, then keep Y after it
  "make both buttons 140 dp wide"                -> every widget of that type
  "add one more field, enter last name, ..."     -> add it first, then apply the rest to the new widget
Returns the same shape as rules.parse, or None.
"""
import re

from .ops import OpError, apply, index, make_id
from .rules import resolve

LEAVES = ("label", "textbox", "textarea", "button", "listbox", "calendar", "image", "component", "richtext")
TYPE_PLURAL = {"buttons": "button", "text boxes": "textbox", "textboxes": "textbox", "fields": "textbox",
               "labels": "label", "dropdowns": "listbox", "drop downs": "listbox", "images": "image"}
SIDE = re.compile(r"side by side|same (?:line|row)|next to each other|left and right|right(?: hand)? side of|"
                  r"to the right of|on the right of|aligned horizontally|align(?:ed)? them horizontally|in one row", re.I)


def normalise(text):
    """Lowercase words only; fix Whisper's usual mishearings of field wording."""
    t = re.sub(r"[-_/]", " ", text.lower())
    t = re.sub(r"[^a-z0-9% ]", " ", t)
    t = re.sub(r"\binter\b|\bentire\b(?= (?:first|last|email|name|mobile|city|pin))", "enter", t)
    return re.sub(r"\s+", " ", t).strip()


def _phrases(node):
    """Ways people say this widget: its id as words ('tbx first name'), its wording without enter/select."""
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", node.id).lower()
    out = {words}
    rest = words.split(" ", 1)[1] if " " in words else ""
    if rest and node.type in LEAVES and len(rest) >= 4:
        out.add(rest)
    for key in ("placeholder", "text"):
        v = node.attrs.get(key)
        if isinstance(v, str) and v.strip():
            v = normalise(v)
            out.add(v)
            stripped = re.sub(r"^(enter|select|choose) ", "", v)
            if len(stripped) >= 4:
                out.add(stripped)
    return {p for p in out if p}


def mentions(text, root, types=LEAVES):
    """Widgets mentioned in the text, in the order they are first mentioned (longest phrase wins a span)."""
    t = " " + normalise(text) + " "
    cands = []
    for wid, (node, _p) in index(root).items():
        if node.type in types:
            for ph in _phrases(node):
                cands.append((len(ph), ph, wid))
    taken, found = [], {}
    for _len, ph, wid in sorted(cands, reverse=True):
        for m in re.finditer(rf"(?<= ){re.escape(ph)}(?= )", t):
            span = (m.start(), m.end())
            if any(a < span[1] and span[0] < b for a, b in taken):
                continue
            taken.append(span)
            found.setdefault(wid, m.start())
    return [wid for wid, _pos in sorted(found.items(), key=lambda kv: kv[1])]


NUMBER_WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
                "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "twenty five": 25, "thirty": 30, "forty": 40,
                "fifty": 50, "hundred": 100}


def words_to_numbers(text):
    """'two and a half percent' -> '2.5 percent', 'five%' -> '5%', 'two point five' -> '2.5' (Whisper writes both)."""
    t = text
    for w, n in sorted(NUMBER_WORDS.items(), key=lambda kv: -len(kv[0])):
        t = re.sub(rf"\b{w} and a half\b", f"{n}.5", t)
        t = re.sub(rf"\b{w} point (\d)", rf"{n}.\1", t)
        t = re.sub(rf"\b{w}\b(?=\s*(?:%|percent|dp|px|pixel))", str(n), t)
    return t


def _pct(text, after_words):
    m = re.search(rf"(\d+(?:\.\d+)?)\s*(?:%|percent)\s*(?:of the (?:total |same )?width\s*)?(?:{after_words})", text, re.I)
    return float(m.group(1)) if m else None


def _fmt(x):
    return f"{int(x)}%" if float(x).is_integer() else f"{x}%"


class _Work:
    """Ops plus the tree they produce, so later steps see earlier ones."""
    def __init__(self, root, selected):
        self.root, self.ops, self.selected = root, [], selected

    def do(self, op):
        self.root, touched = apply(self.root, op, self.selected)
        self.ops.append(op)
        return touched


def ensure_row(w, left, right, row_id=None):
    """Put left and right side by side, left first, inside one horizontal flex."""
    idx = index(w.root)
    (ln, lp), (rn, rp) = idx[left], idx[right]
    if lp is rp and lp.attrs.get("layout") == "horizontal":
        if lp.children.index(ln) > lp.children.index(rn):
            w.do({"op": "move", "id": left, "parent": lp.id, "after": None})
        return lp.id
    if row_id and row_id in idx and idx[row_id][0].type == "flex":
        row = row_id
        w.do({"op": "set", "id": row, "attrs": {"layout": "horizontal"}})
    else:
        row = row_id or make_id(w.root, "flex", {}, hint="Row")
        pos = lp.children.index(ln)
        add = {"op": "add", "type": "flex", "id": row, "parent": lp.id, "attrs": {"layout": "horizontal", "w": "100%"}}
        add["after"] = lp.children[pos - 1].id if pos > 0 else None
        w.do(add)
    w.do({"op": "move", "id": left, "parent": row, "after": None})
    w.do({"op": "move", "id": right, "parent": row, "after": left})
    return row


def _pair(text, root, selected, w):
    """The two widgets a side-by-side or split request is about, as (left, right)."""
    found = mentions(text, w.root)
    if len(found) >= 2:
        # "B ... to the right (side) of A": A (named after the phrase) stays left, B goes right
        m = re.search(r"right(?: hand)? side of|to the right of|on the right of", text, re.I)
        if m:
            after = mentions(text[m.end():], w.root)
            before = mentions(text[:m.start()], w.root)
            if after:
                anchor = after[0]
                mover = next((x for x in before + found if x != anchor), None)
                if mover:
                    return anchor, mover
        # otherwise keep the form's order: whichever comes first in the form goes left
        order = list(index(w.root))
        a, b = found[0], found[1]
        return (a, b) if order.index(a) < order.index(b) else (b, a)
    # no two widgets named: the selected widget's row, if it has exactly two items
    idx = index(w.root)
    if selected in idx:
        node, parent = idx[selected]
        box = node if node.type == "flex" else parent
        kids = [c.id for c in box.children] if box is not None else []
        if len(kids) == 2:
            return kids[0], kids[1]
    return None


ID_PREFIX = {"lbl": "lbl", "lpl": "lbl", "lvl": "lbl", "label": "lbl", "btn": "btn", "button": "btn", "tbx": "tbx",
             "txt": "tbx", "textbox": "tbx", "flx": "flx", "flex": "flx", "img": "img", "image": "img", "lst": "lst",
             "cal": "cal", "seg": "seg"}
ADD_TYPES = {"label": "label", "button": "button", "text box": "textbox", "textbox": "textbox", "field": "textbox",
             "image": "image", "flex": "flex", "container": "flex", "dropdown": "listbox", "drop down": "listbox",
             "date picker": "calendar", "calendar": "calendar"}


def spoken_id(name):
    """'LPL heading' / 'L B L heading' / 'lblHeading' -> 'lblHeading' when it starts with a widget prefix, else None."""
    tokens = re.findall(r"[a-z0-9]+", name.lower())
    if not tokens:
        return None
    if len(tokens) >= 3 and all(len(t) == 1 for t in tokens[:3]) and "".join(tokens[:3]) in ID_PREFIX:
        tokens = ["".join(tokens[:3])] + tokens[3:]          # spelled out: "l b l heading"
    head = tokens[0]
    if head in ID_PREFIX and len(tokens) > 1:
        return ID_PREFIX[head] + "".join(t.capitalize() for t in tokens[1:])
    for p in sorted(ID_PREFIX, key=len, reverse=True):     # one word: "lblheading"
        if head.startswith(p) and len(head) > len(p) + 1:
            return ID_PREFIX[p] + head[len(p):].capitalize() + "".join(t.capitalize() for t in tokens[1:])
    return None


def properties(text):
    """Spoken property settings anywhere in a sentence -> Spec attrs."""
    # settings are read outside quoted texts: "Simple, secure banking." must not make a label secure
    quoted = re.sub(r'"[^"]*"', '""', text)
    t = words_to_numbers(quoted.lower())
    size = r"(preferred|\d+(?:\.\d+)?\s*(?:%|percent|dp|px|pixels?))"
    glue = r"(?:\s+(?:should|must|will)\s+be)?(?:\s+(?:given|set))?(?:\s+(?:as|to|is|of|at|=))?\s*"
    out = {}

    def norm(v):
        v = v.replace("percent", "%").replace("pixels", "dp").replace("pixel", "dp").replace("px", "dp").replace(" ", "")
        return v

    # "min height 42dp": a paragraph keeps its room when its text is shorter (cards whose links line up)
    m = re.search(rf"\bmin(?:imum)?[ -]?height{glue}{size}", t)
    if m:
        out["minh"] = norm(m.group(1))
        t = t[:m.start()] + t[m.end():]
    for key, word in (("w", r"width"), ("h", r"height"), ("top", r"top"), ("left", r"left")):
        m = re.search(rf"\b{word}{glue}{size}", t)
        if m:
            out[key] = norm(m.group(1))
    m = re.search(rf"\bcent(?:er|re)\s*x{glue}(\d+(?:\.\d+)?)\s*(?:%|percent)", t)
    if m:
        out["cx"] = f"{m.group(1)}%"
    m = re.search(rf"\bcent(?:er|re)\s*y{glue}(\d+(?:\.\d+)?)\s*(?:%|percent)", t)
    if m:
        out["cy"] = f"{m.group(1)}%"
    if "cx" not in out and re.search(r"\b(?:cent(?:er|re)[- ]?(?:aligned|align)|centered|centred|in the (?:center|centre))\b", t):
        out["cx"] = "50%"
    # typed scripts: "right 0dp", "bottom 25dp", "layout vertical", "skin sknflx0f2233", placeholder "…",
    # "masked", "align right"; a quoted text keeps its commas and full stops ("Accounts, transfers and …")
    for key, word in (("right", r"right"), ("bottom", r"bottom")):
        m = re.search(rf"\b{word}{glue}{size}", t)
        if m:
            out[key] = norm(m.group(1))
    m = re.search(r"\blayout\s+(?:as |to |is |=\s*)?(vertical|horizontal|free)\b", t)
    if m:
        out["layout"] = m.group(1)
    m = re.search(r"\bskin\s+(?:as |to |is |=\s*)?([A-Za-z][A-Za-z0-9]{2,})\b", quoted)
    if m:
        out["skin"] = m.group(1)
    m = re.search(r"\bplaceholder\s+(?:as |to |is |=\s*)?\"([^\"]*)\"", text, re.I) \
        or re.search(r"\bplaceholder\s+(?:as |to |is |=\s*)?(.+?)(?=\s*,\s|\s*$)", text, re.I)
    if m:
        out["placeholder"] = m.group(1).strip()
    if re.search(r"\b(?:masked|secure(?: entry)?)\b", t):
        out["secure"] = True
    m = re.search(r"\bmax(?:imum)?\s*length\s+(?:of\s+)?(\d+)\b", t)
    if m:
        out["maxlen"] = int(m.group(1))
    m = re.search(r"\balign(?:ed)?\s+(?:to the\s+)?(?:(top|middle|bottom)\s+)?(left|center|centre|right)\b", t)
    if m:
        row = {"top": 0, None: 3, "middle": 3, "bottom": 6}[m.group(1)]       # contentalignment 1-9, in rows of three
        out["align"] = row + {"left": 1, "center": 2, "centre": 2, "right": 3}[m.group(2)]
    m = re.search(r"\btext\s+(?:as |is |to |of |=\s*)?\"([^\"]*)\"", text, re.I)
    if m:
        out["text"] = m.group(1)
        return out
    m = re.search(r"\b(?:give it |with |set )?(?:the )?text\s+(?:as |is |to |of |should be |=\s*)?['\"]?(.+?)['\"]?"
                  r"(?=\s+and\s+(?:make|set|give|the|its?)\b|\s*[.,;]\s|\s*[.,;]?$)", text, re.I)
    if m:
        out["text"] = m.group(1).strip()[:1].upper() + m.group(1).strip()[1:]
    return out


COMPOUND_ADD = re.compile(r"\b(?:create|add|insert)\s+(?:a |an |one )?(?:label|button|text ?box|field|image|flex|container|drop ?down)\s+"
                          r"(?:called|named|with (?:the )?id|id)\s+(.+?)(?=\s+(?:and|with|which|that|give|set|make)\b|[.,;]|$)", re.I)


TYPED_ID = re.compile(r"(?:lbl|btn|tbx|flx|img|lst|cal|seg|txa|rtx)[A-Z0-9]\w*")   # flxLeftPanel, tbx4: typed, kept as is


def compound(utterance):
    """True for sentences the line rules would misread: an add with a spoken id, or several property settings."""
    m = COMPOUND_ADD.search(utterance)
    if m and (spoken_id(m.group(1)) or TYPED_ID.fullmatch(m.group(1).strip())):
        return True
    # "add a text box for last name to the right of first name, 48% each": the add rule would keep the whole
    # layout request as the placeholder
    if re.search(r"\b(?:add|insert)\b", utterance, re.I) and (SIDE.search(utterance) or _pct(utterance, r"each|width each")):
        return True
    return len({k for k in properties(utterance) if k != "text"}) >= 2


def parse(utterance, root, selected=None, last=None, components=None):
    text = utterance.strip()
    low = text.lower()
    w = _Work(root, selected)
    said = []
    try:
        # 0. "create a label called LBL heading and give it the text …, width preferred, center X 50%"
        m = re.search(r"\b(?:create|add|insert)\s+(?:a |an |one )?(label|button|text ?box|field|image|flex|container|drop ?down|date picker|calendar)\s+"
                      r"(?:called|named|with (?:the )?id|id)\s+(.+?)(?=\s+(?:and|with|which|that|give|set|make)\b|[.,;]|$)", low)
        if m and (spoken_id(m.group(2)) or TYPED_ID.fullmatch(text[m.start(2):m.end(2)].strip())):
            wtype = ADD_TYPES[m.group(1).replace("  ", " ")]
            attrs = properties(text[m.end():])
            typed = text[m.start(2):m.end(2)].strip()       # same offsets: low is text.lower()
            # a typed id that is already Visualizer-style (flxLeftPanel) keeps its casing; spoken ones are rebuilt
            wid = typed if TYPED_ID.fullmatch(typed) else spoken_id(m.group(2))
            w.do({"op": "add", "type": wtype, "id": wid, "attrs": attrs})
            said.append(f"added {wtype} {wid}" + (" with " + ", ".join(f"{k}={v}" for k, v in attrs.items()) if attrs else ""))
            return _done(w, said)

        # 1. "add one more field, enter last name, ..." (only alongside a layout request; plain adds are rules')
        m = re.search(r"\badd (?:one more|another|a|an|one)\s+(?:text ?box|field|text field|input)\s*,?\s*(?:for|called|named)?\s*"
                      r"(?:enter\s+)?([a-z][a-z ]{1,30}?)(?=,| and |\.|$| to the right| on the right| right(?: hand)? side| next to"
                      r"| beside| side by side| on the same| in one row| below| under| after)", low)
        layout_words = SIDE.search(text) or _pct(text, "each|width|of the") or re.search(r"\b50\s*-?\s*50\b|split", low)
        if m and layout_words:
            field = m.group(1).strip()
            after = mentions(text[:m.start()] + " " + text[m.end():], w.root)
            add = {"op": "add", "type": "textbox", "attrs": {"placeholder": f"Enter {field}"}}
            if after:
                add["parent"], add["after"] = index(w.root)[after[0]][1].id, after[0]
            new_id = w.do(add)
            said.append(f"added '{field}' field")

        # 2. width split: "48% each ... 2% gap", "50-50", "split it across"
        each = _pct(text, r"each|of the (?:total )?width|width each")
        gap = _pct(text, r"gap|space|spacing|in between|apart")
        if each is None and re.search(r"\b50\s*-?\s*50\b|split (?:it|the width|equally)|equal width", low):
            each = (100 - (gap or 0)) / 2
        if each is not None:
            pair = _pair(text, root, selected, w)
            if pair:
                left, right = pair
                ensure_row(w, left, right)
                w.do({"op": "set", "id": left, "attrs": {"w": _fmt(each)}})
                attrs = {"w": _fmt(each)}
                if gap:
                    attrs["left"] = _fmt(gap)
                w.do({"op": "set", "id": right, "attrs": attrs})
                said.append(f"{left} and {right} side by side at {_fmt(each)} each" + (f" with a {_fmt(gap)} gap" if gap else ""))
                return _done(w, said)

        # 3. side by side, optionally in a named flex
        if SIDE.search(text):
            nm = re.search(r"\b(?:create|add|make)\s+(?:one\s+|a\s+|an\s+)?(?:common\s+|new\s+)?flex\s+(?:called\s+|named\s+)?"
                           r"(flx(?:\s+[a-z]+){1,3}?|[a-z]+(?:\s+[a-z]+)?)(?=\s+(?:and|which|that|with|in)\b|,|\.)", low)
            row_id = None
            if nm:
                words = [x for x in nm.group(1).split() if x != "flx"]
                row_id = "flx" + "".join(x.capitalize() for x in words)
            pair = _pair(text, root, selected, w)
            if pair:
                before = len(w.ops)
                row = ensure_row(w, pair[0], pair[1], row_id)
                said.append(f"{pair[0]} and {pair[1]} are side by side in {row}" if len(w.ops) > before
                            else f"{pair[0]} and {pair[1]} are already side by side")
                return _done(w, said)
            if re.search(r"aligned? (?:them )?horizontally|horizontal", low) and selected in index(w.root):
                node, parent = index(w.root)[selected]
                box = node if node.type == "flex" else parent
                if box is not None and box.attrs.get("layout") != "horizontal":
                    w.do({"op": "set", "id": box.id, "attrs": {"layout": "horizontal"}})
                    said.append(f"{box.id} now lays its widgets out horizontally")
                else:
                    said.append(f"{box.id if box is not None else selected} is already horizontal")
                return _done(w, said)

        # 4. order: "X above Y (and below Z)", "X below Z (and above Y)"
        m = re.search(r"\b(?:take|move|put|place|keep|bring)\s+(.+?)\s+(above|below|under)\s+(.+?)(?:\s*,?\s+and\s+(above|below|under)\s+(.+?))?\s*[.?!]*$", text, re.I)
        if m:
            x = resolve(m.group(1), w.root, selected, last)
            rel = {m.group(2).lower(): m.group(3)}
            if m.group(4):
                rel[m.group(4).lower()] = m.group(5)
            above = resolve(rel.get("above", ""), w.root, selected, last) if "above" in rel else None
            below = resolve(rel.get("below") or rel.get("under") or "", w.root, selected, last) if ("below" in rel or "under" in rel) else None
            if x and (above or below) and x not in (above, below):
                idx = index(w.root)
                if below:
                    w.do({"op": "move", "id": x, "parent": idx[below][1].id, "after": below})
                else:
                    sibs = idx[above][1].children
                    pos = sibs.index(idx[above][0])
                    prev = sibs[pos - 1].id if pos > 0 else None
                    w.do({"op": "move", "id": x, "parent": idx[above][1].id, "after": prev if prev != x else None})
                if above and below:
                    idx = index(w.root)
                    p = idx[x][1]
                    if idx[above][1] is p and p.children.index(idx[above][0]) < p.children.index(idx[x][0]):
                        w.do({"op": "move", "id": above, "parent": p.id, "after": x})
                said.append(f"moved {x}")
                return _done(w, said)

        # 5. "give a left of 2.5% to all the widgets", "left 10 dp for the email and the button"
        spoken = words_to_numbers(low)
        if re.search(r"\b(?:left|indent|gap|spacing)\b", spoken):
            vals = re.findall(r"(\d+(?:\.\d+)?)\s*(%|percent|dp|px|pixels?)", spoken)
            if vals:
                num, unit = vals[-1]          # people correct themselves: the last figure said wins
                unit = "%" if unit in ("%", "percent") else "dp"
                value = f"{num.rstrip('0').rstrip('.') if '.' in num else num}{unit}"
                named = mentions(text, w.root)
                if len(named) >= 2 and not re.search(r"\ball (?:the |of the )?widgets\b", low):
                    targets = named
                else:
                    targets = [n.id for n, p in index(w.root).values()
                               if n.type in LEAVES and p is not None]
                for t in targets:
                    w.do({"op": "set", "id": t, "attrs": {"left": value}})
                note = f" (you also said {vals[0][0]}{'%' if vals[0][1] in ('%', 'percent') else 'dp'}; I used the last one)" \
                    if len({v[0] for v in vals}) > 1 else ""
                said.append(f"left {value} on {', '.join(targets)}{note}")
                return _done(w, said)

        # 6. "make both buttons 140 dp wide"
        m = re.search(r"\b(?:make|set)\s+(?:both|all|the two|all the|all of the)?\s*(?:the\s+)?(buttons|text ?boxes|fields|labels|drop ?downs|images)"
                      r"\s+(?:to\s+)?(\d+(?:\.\d+)?)\s*(dp|px|pixels|%|percent)\s*(?:wide|width)?", low)
        if m:
            wtype = TYPE_PLURAL.get(m.group(1).replace("textboxes", "text boxes"), TYPE_PLURAL.get(m.group(1)))
            unit = {"px": "dp", "pixels": "dp", "percent": "%"}.get(m.group(3), m.group(3))
            targets = [n.id for n, _p in index(w.root).values() if n.type == wtype]
            for t in targets:
                w.do({"op": "set", "id": t, "attrs": {"w": f"{m.group(2).rstrip('0').rstrip('.') if '.' in m.group(2) else m.group(2)}{unit}"}})
            if targets:
                said.append(f"{len(targets)} {m.group(1)} are now {m.group(2)}{unit} wide")
                return _done(w, said)
        # 7. several properties of one widget: "make it center aligned, width preferred, height 40 dp"
        props = {k: v for k, v in properties(text).items() if k != "text"}
        if len(props) >= 2 or (props and re.search(r"\b(?:width|height|cent(?:er|re))\b", low)):
            named = mentions(text, w.root, types=LEAVES + ("flex", "scrollflex"))
            target = named[0] if named else (selected or last if re.search(r"\b(?:it|this|that)\b", low) else None)
            if target and target in index(w.root):
                w.do({"op": "set", "id": target, "attrs": props})
                said.append(f"{target}: " + ", ".join(f"{k}={v}" for k, v in props.items()))
                return _done(w, said)
    except (OpError, KeyError, ValueError):
        return None
    return _done(w, said) if w.ops else None


def _done(w, said):
    msg = "; ".join(said)
    if msg and not re.match(r"[a-z]+[A-Z]", msg):   # capitalise prose, never a widget id like tbxFirstName
        msg = msg[:1].upper() + msg[1:]
    return {"kind": "ops", "ops": w.ops, "say": msg + "." if msg else ""}
