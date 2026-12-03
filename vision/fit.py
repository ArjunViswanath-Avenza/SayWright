"""Fit a Figma-built form to its tablet and mobile frames by measuring, not guessing.

The planner reads the narrower frames as hints (what stacks, hides, rewords). This pass checks the result: render the
form at the frame's own width, match what is shown to the frame's layers, and write breakpoint values that move each
widget to where the frame has it. Run a few times: a correction moves what follows it in a flow.

Matching (exact, from Figma's own layers):
  texts    a shown label / button / link to the frame text with the same words (one to one, nearest first)
  panels   a skinned container to the frame panel holding the same matched texts (cards, banners, boxes)
  icons    text-less leaves inside a matched panel to the frame's images there, in order, when the counts agree
Corrections, per child, relative to what it sits in (flow-aware): top / left (dp, or % kept as %), widths of
skinned panels and wrapping labels, fixed heights of skinned panels, icon sizes. A shown text the frame does not have
is hidden (its largest container holding nothing the frame has). Desktop is left alone: the planner builds it from
that frame directly.
"""
import re

NUM = re.compile(r"^(-?\d+(?:\.\d+)?)(dp|%|px)?$")
norm = lambda s: re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()  # noqa: E731


def _val(attrs, bp, key):
    k = f"{bp}.{key}"
    return attrs[k] if k in attrs else attrs.get(key)


def _num(v):
    m = NUM.match(str(v)) if v is not None else None
    return (float(m.group(1)), m.group(2) or "dp") if m else None


def _fmt(x, unit):
    x = round(x, 1) if unit == "%" else round(x)
    return f"{int(x) if float(x).is_integer() else x}{unit}"


def frame_items(layers):
    """Texts, panels and images of a frame, with phone chrome (status bar, home indicator) left out."""
    texts = [{"text": it["text"], "box": list(it["img"]), "look": it.get("look") or {}} for it in layers.items if it["type"] == "text"]
    top = 0.0
    clock = [t for t in texts if re.fullmatch(r"\d{1,2}:\d\d", t["text"].strip()) and t["box"][3] < 60]
    if clock:
        bar = [it for it in layers.items if it["type"] == "panel" and it["img"][1] <= 0 and it["img"][3] <= 60]
        top = max([b["img"][3] for b in bar] or [clock[0]["box"][3] + 10])
    keep = lambda b: b[1] >= top - 1 and not (b[3] - b[1] <= 6 and b[1] > layers.H - 20)  # noqa: E731
    texts = [t for t in texts if keep(t["box"])]
    panels = [{"box": list(it["img"])} for it in layers.items if it["type"] == "panel" and keep(it["img"])]
    images = [{"box": list(it["img"]), "fid": layers.images.get(id(it))} for it in layers.items if it["type"] == "image" and keep(it["img"])]
    for p in panels:
        p["texts"] = {i for i, t in enumerate(texts) if _inside(t["box"], p["box"])}
    return {"texts": texts, "panels": panels, "images": images, "top": top, "W": layers.W}


def _inside(a, b, slack=1):
    return a[0] >= b[0] - slack and a[1] >= b[1] - slack and a[2] <= b[2] + slack and a[3] <= b[3] + slack


def offset(shown, texts, leaves):
    """How far down the frame has the form's content (a phone status bar the form does not have, a header): the median
    of what the texts found once on each side say. Texts that repeat ("From ID" on every field, an email typed twice) are
    then matched at the aligned place: by raw position, a 47 px offset matched the next field's badge."""
    from collections import Counter
    fc = Counter(norm(t["text"]) for t in texts)
    sc = Counter(norm(shown[i]["text"]) for i in leaves)
    d = sorted(t["box"][1] - (shown[i]["tbox"] or shown[i]["box"])[1] for t in texts for i in leaves
               if norm(t["text"]) and norm(t["text"]) == norm(shown[i]["text"]) and fc[norm(t["text"])] == 1 and sc[norm(t["text"])] == 1)
    return d[len(d) // 2] if d else 0.0


def corrections(idx, root, shown, frame, bp, width, narrow=None):
    """idx: {id: (node, parent)} of the session tree; shown: boxes.mjs output for this width.
    -> (ops, report) ops are session.edit ops with bN.* attrs."""
    texts = frame["texts"]
    # 1. texts, one to one: same words first, then one inside the other; nearest by position
    leaves = [i for i, b in shown.items() if b["text"] and i in idx]
    shift = offset(shown, texts, leaves)
    pairs, used = {}, set()
    for exact in (True, False):
        for fi, ft in enumerate(texts):
            if fi in pairs.values():
                continue
            a = norm(ft["text"])
            cands = [i for i in leaves if i not in used and a and (norm(shown[i]["text"]) == a if exact else
                     (a in norm(shown[i]["text"]) or norm(shown[i]["text"]) in a) and min(len(a), len(norm(shown[i]["text"]))) >= 4)]
            if cands:
                best = min(cands, key=lambda i: abs(shown[i]["box"][1] + shift - ft["box"][1]) + abs(shown[i]["box"][0] - ft["box"][0]) / 2)
                pairs[best] = fi
                used.add(best)
    if not pairs:
        return [], {"matched": 0}
    # the frame's top (phone header, status bar) is not the form's: line both up on the first text they share
    first = min(pairs, key=lambda i: texts[pairs[i]]["box"][1])
    dy0 = texts[pairs[first]]["box"][1] - (shown[first]["tbox"] or shown[first]["box"])[1]
    fig = lambda b: [b[0], b[1] - dy0, b[2], b[3] - dy0]  # noqa: E731

    target = {}             # id -> Figma box (form coordinates) for texts, panels and icons
    own = {}                # id -> the box of the shown widget that the target is compared with
    for i, fi in pairs.items():
        target[i] = fig(texts[fi]["box"])
        own[i] = shown[i]["tbox"] or shown[i]["box"]

    def kids(n):
        return [c for c in n.children if c.id in shown]

    def matched_texts(n):
        out = set()
        if n.id in pairs:
            out.add(pairs[n.id])
        for c in kids(n):
            out |= matched_texts(c)
        return out

    # 2. skinned containers to frame panels with the same texts; 3. icons inside them, in order
    area = lambda b: (b[2] - b[0]) * (b[3] - b[1])  # noqa: E731
    W = max((p["box"][2] for p in frame["panels"]), default=width)
    claimed = []
    for wid, (node, _p) in sorted(idx.items(), key=lambda kv: area(shown[kv[0]]["box"]) if kv[0] in shown else 0):
        if wid not in shown or not node.children or not shown[wid]["skinned"] or wid == "flxMain":
            continue
        mt = matched_texts(node)
        # the page itself is not a card: a frame-wide panel holding most of the frame is left out
        same = [p for p in frame["panels"] if p["texts"] == mt and mt and not (p["box"][2] - p["box"][0] >= 0.95 * W and len(mt) > 0.6 * len(texts))]
        if not same:
            continue
        b = shown[wid]["box"]
        p = min(same, key=lambda p: abs((p["box"][2] - p["box"][0]) - (b[2] - b[0])) + abs((p["box"][3] - p["box"][1]) - (b[3] - b[1])))
        target[wid], own[wid] = fig(p["box"]), b
        icons_shown = [d for d in _walk(node) if d.id in shown and not d.children and not shown[d.id]["text"] and d.id != wid and d.id not in target]
        icons_fig = [im for im in frame["images"] if _inside(im["box"], p["box"]) and not any(im is c for c in claimed)]
        icons_shown.sort(key=lambda d: (round(shown[d.id]["box"][1] / 8), shown[d.id]["box"][0]))
        icons_fig.sort(key=lambda im: (round(im["box"][1] / 8), im["box"][0]))
        if icons_shown and len(icons_shown) == len(icons_fig):
            pairs_i = list(zip(icons_shown, icons_fig))
        else:       # some hidden on this size: nearest by centre, inside the panel, if close and of a like size
            pairs_i, free = [], list(icons_fig)
            pb = shown[wid]["box"]
            for d in icons_shown:
                sb = shown[d.id]["box"]
                rel = ((sb[0] + sb[2]) / 2 - pb[0], (sb[1] + sb[3]) / 2 - pb[1])
                best = min(free, key=lambda im: abs((im["box"][0] + im["box"][2]) / 2 - p["box"][0] - rel[0]) + abs((im["box"][1] + im["box"][3]) / 2 - p["box"][1] - rel[1]), default=None)
                if best is None:
                    break
                dist = abs((best["box"][0] + best["box"][2]) / 2 - p["box"][0] - rel[0])
                if dist < 0.25 * (p["box"][2] - p["box"][0]) and 0.4 < (best["box"][2] - best["box"][0]) / max(1, sb[2] - sb[0]) < 2.5:
                    pairs_i.append((d, best))
                    free.remove(best)
        for d, im in pairs_i:
            target.setdefault(d.id, fig(im["box"]))
            own.setdefault(d.id, shown[d.id]["box"])
            claimed.append(im)

    def err(n):
        """How far the frame has this widget from where it is: its own match, else the median of what it holds."""
        if n.id in target:
            t, o = target[n.id], own[n.id]
            return (t[0] - o[0], t[1] - o[1])
        if n.id == "flxMain":
            return (0.0, 0.0)      # the page: everything else moves inside it
        # an unmatched container is where its first placed child says: a stack's place is its top. (Not a median:
        # gaps that are off further down would move the whole container, and every pass again)
        for c in kids(n):
            e = err(c)
            if e is not None:
                return e
        return None

    globals().setdefault("_debug", {})["target"] = target
    ops, report = [], {"matched": len(pairs), "of": len(texts), "panels": 0, "moved": 0, "hidden": []}

    def setv(n, key, value):
        ops.append({"op": "set", "id": n.id, "attrs": {f"{bp}.{key}": value}})

    def shift(n, parent, axis, d):
        """Move n by d px along x or y, through whichever of left/right or top/bottom places it. -> px moved
        (less than d when a margin would go below zero: what is left is for its children to take up)."""
        a = n.attrs
        if n.id == "flxMain" or (axis == "x" and _val(a, bp, "w") == "100%"):
            return 0
        near, far = ("left", "right") if axis == "x" else ("top", "bottom")
        cnt = "cx" if axis == "x" else "cy"
        if _val(a, bp, cnt) not in (None, "unset", "none"):
            return 0
        pw = shown[parent.id]["box"][2] - shown[parent.id]["box"][0] if parent and parent.id in shown else width
        for key, sign in ((near, 1), (far, -1)):
            cur = _num(_val(a, bp, key))
            if cur is None:
                continue
            v, unit = cur
            nv = v + sign * (d if unit != "%" else d / max(pw, 1) * 100)
            moved = d
            if nv < 0:      # never a negative margin: what is left goes to the children (and boxes never overlap)
                moved, nv = d - sign * (nv if unit != "%" else nv * max(pw, 1) / 100), 0
            if moved:
                setv(n, key, _fmt(nv, unit))
            return moved
        setv(n, near, _fmt(max(0, d), "dp"))
        return max(0, d)

    def visit(n, eff):
        """eff: where n's own error stands after its correction; children are placed relative to it (flows: to the
        sibling before them). A widget that cannot move keeps its place, so its children take up the difference."""
        lay = _val(n.attrs, bp, "layout") or "free"
        prev = eff
        for c in kids(n):
            e = err(c)
            ref_x = prev[0] if lay == "horizontal" else eff[0]
            ref_y = prev[1] if lay == "vertical" else eff[1]
            got = [ref_x, ref_y]
            if e is not None:
                dx, dy = e[0] - ref_x, e[1] - ref_y
                my = dy if abs(dy) < 2 else shift(c, n, "y", dy)
                mx = dx if abs(dx) < 2 else shift(c, n, "x", dx)
                got = [ref_x + mx, ref_y + my]
                report["moved"] += abs(dy) >= 2 or abs(dx) >= 2
            if e is not None or lay in ("vertical", "horizontal"):
                prev = tuple(got) if e is not None else prev
            visit(c, tuple(got))

    visit(root, (0.0, 0.0))

    # sizes: skinned panels and icons take the frame's size; a label wraps where the frame wraps
    for wid, t in target.items():
        node, parent = idx[wid]
        b = shown[wid]["box"]
        pw = shown[parent.id]["box"][2] - shown[parent.id]["box"][0] if parent is not None and parent.id in shown else width
        tw, th, gw, gh = t[2] - t[0], t[3] - t[1], b[2] - b[0], b[3] - b[1]
        is_text = wid in pairs
        if not is_text:
            report["panels"] += bool(node.children)
            cur = _num(_val(node.attrs, bp, "w"))
            if cur and abs(tw - gw) > 3:
                pct = tw / pw * 100
                if cur[1] == "%" and pct > 100.5 and parent is not None and parent.id in shown and not shown[parent.id]["skinned"] \
                        and parent.id != "flxMain" and _num(_val(parent.attrs, bp, "w")):
                    # wider than what it sits in: the container is too narrow (a page inset), widen that instead
                    gp = idx[parent.id][1]
                    gpw = shown[gp.id]["box"][2] - shown[gp.id]["box"][0] if gp is not None and gp.id in shown else width
                    want_pw = tw / (cur[0] / 100)
                    pu = _num(_val(parent.attrs, bp, "w"))[1]
                    setv(parent, "w", _fmt(min(100, want_pw / gpw * 100), "%") if pu == "%" else _fmt(want_pw, "dp"))
                else:
                    setv(node, "w", _fmt(min(100.0, pct), "%") if cur[1] == "%" else _fmt(tw, "dp"))
            cur = _num(_val(node.attrs, bp, "h"))
            if cur and cur[1] == "dp":
                want = th
                if narrow and node.children and wid in narrow:
                    inner_fig = [target[d.id] for d in _walk(node) if d is not node and d.id in target]
                    pad = max(0.0, t[3] - max(b[3] for b in inner_fig)) if inner_fig else 0.0
                    inner = [narrow[d.id]["box"] for d in _walk(node) if d is not node and d.id in narrow and not d.children]
                    if inner:
                        want = max(want, max(b[3] for b in inner) - narrow[wid]["box"][1] + pad)
                if abs(want - gh) > 3:
                    setv(node, "h", _fmt(want, "dp"))
        elif node.type == "button" and not shown[wid]["skinned"] and shown[wid]["tbox"]:
            words = shown[wid]["tbox"][2] - shown[wid]["tbox"][0]
            cur = _num(_val(node.attrs, bp, "w"))
            if cur and gw > words * 1.2 + 8:
                setv(node, "w", _fmt(words * 1.06 + 8, "dp"))   # room for a font that runs a little wider in Visualizer
        elif node.type in ("label", "richtext"):
            fig_lines = max(1, round(th / max(1.0, (gh / max(1, shown[wid]["lines"] or 1)))))
            if shown[wid]["lines"] and fig_lines != shown[wid]["lines"]:
                cur = _num(_val(node.attrs, bp, "w"))
                want = tw + 6
                if cur:
                    setv(node, "w", _fmt(want / pw * 100, "%") if cur[1] == "%" else _fmt(want, "dp"))

    for wid, (node, parent) in idx.items():
        if wid in target or wid not in shown or not shown[wid]["skinned"] or not node.children or wid == "flxMain":
            continue
        mt = matched_texts(node)
        if not mt or len(mt) > 0.6 * len(texts):
            continue
        b = shown[wid]["box"]
        near = [q for q in frame["panels"] if all(abs(u - v) <= 12 for u, v in zip(fig(q["box"]), b))]
        if not near and not any(q["texts"] == mt for q in frame["panels"]):
            setv(node, "skin", "slFbox")
            report.setdefault("unboxed", []).append(wid)

    # what the frame does not have: hide its largest container that holds nothing the frame has
    have = {wid for wid in target}
    def holds(n):
        return n.id in have or any(holds(c) for c in kids(n))
    for wid in leaves:
        if wid in pairs or wid not in idx:
            continue
        node, parent = idx[wid]
        top = node
        while parent is not None and parent.type != "form" and parent.id != "flxMain" and not holds(parent):
            top = parent
            parent = idx[parent.id][1]
        if top.id not in report["hidden"]:
            report["hidden"].append(top.id)
            setv(top, "visible", False)
    return ops, report


def _walk(n):
    yield n
    for c in n.children:
        yield from _walk(c)


def score(shown, frame):
    """Mean distance (px) between the frame's texts and the matched shown texts, after lining up the tops."""
    texts = frame["texts"]
    leaves = {i: b for i, b in shown.items() if b["text"]}
    shift = offset(shown, texts, list(leaves))
    got = []
    for ft in texts:
        c = [b for b in leaves.values() if norm(b["text"]) == norm(ft["text"])]
        if c:
            b = min(c, key=lambda b: abs(b["box"][1] + shift - ft["box"][1]) + abs(b["box"][0] - ft["box"][0]))
            got.append((ft["box"], b["tbox"] or b["box"]))
    if not got:
        return None
    # lined up on the median of the texts found once each side (one wrapped header text used to offset everything)
    dy0 = shift
    d = [abs(f[0] - s[0]) + abs(f[1] - dy0 - s[1]) for f, s in got]
    return {"matched": len(got), "of": len(texts), "mean": round(sum(d) / len(d), 1), "worst": round(max(d))}


def phone_bar(frame, known):
    """A full-width bar at the top of the phone frame whose texts the form does not have at all ("Open an account"
    between a back and a close button). -> {"box", "texts", "images"} in frame px, or None."""
    texts = frame["texts"]
    have = [t for t in texts if norm(t["text"]) in known]
    if not have:
        return None
    first = min(t["box"][1] for t in have)
    W = frame.get("W") or max((p["box"][2] for p in frame["panels"]), default=0)
    for p in sorted(frame["panels"], key=lambda q: q["box"][1]):
        b = p["box"]
        if b[1] < frame["top"] - 1 or b[3] > first + 1 or b[2] - b[0] < 0.9 * W or not p["texts"] or b[3] - b[1] > 120:
            continue
        if any(norm(texts[i]["text"]) in known for i in p["texts"]):
            continue
        return {"box": b, "texts": [texts[i] for i in sorted(p["texts"])],
                "images": [im for im in frame["images"] if _inside(im["box"], b) and im.get("fid")]}
    return None
