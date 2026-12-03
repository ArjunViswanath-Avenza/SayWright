"""Figma Auto Layout -> Visualizer form tree, one to one (trial, 2026-12-02).

The guessing planner (plan.py / responsive.py / observe.py / fit.py) flattens a frame into loose boxes and works the rows,
columns, gaps and sizes out again. A Figma file made with Auto Layout already says all of it: 76% of the Avenza onboarding
frames' containers are Auto Layout, with every child's sizing (fixed / hug / fill). This reads the tree as drawn:

  Auto Layout column / row        FlexContainer vertical / horizontal
  item spacing, padding           the child's top / left (from the drawn boxes, so space-between and odd gaps are exact)
  hug / fixed / fill              preferred / dp / % (a row's one fill child beside fixed ones: free layout, left + right)
  centre on the cross axis        centerX / centerY
  a frame without Auto Layout,    free layout, children at their drawn place; constraints right / centre / stretch kept
  or with absolute children
  TEXT                            Label (one line: its drawn height, text centred in it; wrapping: min height, top)
  a filled box with one text      Button
  a bordered box, caption + value a field: the value becomes a TextBox (a Dropdown when a chevron sits beside it)
  vectors, "Icon" frames, images  Image (exported by Figma; an empty box of the size while Figma's limit is on)
  each size's frame               its own page, shown only on its breakpoint (as figma.run_sizes)

Phone frames lose the phone's own status bar and home indicator. Radial-gradient glows are left out (a build cannot draw
them). Not mapped: Auto Layout grid (41 frames) and wrap (2) are laid out as plain flows.
"""
import hashlib
import re

from vcp.spec import DELETE, Node

from figma import Layers, CONTAINERS, SHAPES, VECTORS, fill_of, hex8, colour, is_icon, paints, radius_of, shadow_of, stroke_of, visible, blurred, texts_in, descend

PAGE = {"desktop": "flxPage", "tablet": "flxPageTab", "mobile": "flxPageMob"}
SUFFIX = {"desktop": "", "tablet": "Tab", "mobile": "Mob"}
CHEVRON = re.compile(r"chevron|caret|arrow|dropdown|select", re.I)


def pct(v, whole):
    return f"{min(100.0, round(100 * v / whole, 2)):g}%" if whole > 0 else "100%"


def dp(v):
    return f"{max(0, round(v))}dp"


class Ids:
    def __init__(self):
        self.taken = {"flxMain"}

    def make(self, prefix, words, suffix=""):
        w = re.findall(r"[A-Za-z0-9]+", words or "")
        stem = "".join(x[:1].upper() + x[1:].lower() for x in w[:3]) or {"flx": "Group", "img": "Icon", "lbl": "Text"}.get(prefix, "Item")
        if stem[0].isdigit():
            stem = "N" + stem
        base = prefix + stem + suffix
        cand, n = base, 2
        while cand in self.taken:
            cand, n = f"{prefix}{stem}{n}{suffix}", n + 1
        self.taken.add(cand)
        return cand


class Page:
    """One Figma frame -> one page (a flex tree)."""

    def __init__(self, frame, size, key, ids, skin, images, fonts=None, pictures=None, decisions=None):
        self.frame, self.size, self.key, self.ids, self.skin, self.images = frame, size, key, ids, skin, images
        self.pictures = pictures or {}     # region node id -> its picture's file name (Figma export, drawn, or uploaded)
        self.decisions = decisions or {}   # region node id -> "image" (default) | "widgets" | "upload:<file>"
        self.regions = []                  # complex regions found, for the app to show
        self.fonts = fonts or {}         # Figma font family -> the project font file's name (Inter -> Inter-Regular)
        b = frame["absoluteBoundingBox"]
        self.x0, self.y0 = b["x"], b["y"]
        self.icons = {}           # Figma node id -> png name (exported or wanted)
        self.notes = []
        self.counts = {"containers": 0, "auto": 0, "free": 0, "labels": 0, "buttons": 0, "inputs": 0, "images": 0}
        self.cut = self.status_bar() if size != "desktop" else 0
        self.H = b["height"] - self.cut

    # ----- geometry -----
    def box(self, n):
        b = n.get("absoluteBoundingBox") or {}
        return [b.get("x", 0) - self.x0, b.get("y", 0) - self.y0 - self.cut,
                b.get("x", 0) - self.x0 + b.get("width", 0), b.get("y", 0) - self.y0 - self.cut + b.get("height", 0)]

    def status_bar(self):
        """A phone frame's status bar: the band of the top 60 px holding a clock (9:41). -> its height, or 0."""
        top = 0
        for n in descend(self.frame):
            if n["type"] == "TEXT" and re.fullmatch(r"\d{1,2}:\d\d", (n.get("characters") or "").strip()):
                b = n.get("absoluteBoundingBox") or {}
                if b.get("y", 1e9) + b.get("height", 0) - self.y0 < 60:
                    top = max(top, b["y"] + b["height"] - self.y0 + 10)
        if not top:
            return 0
        for n in descend(self.frame):
            b = n.get("absoluteBoundingBox") or {}
            y0, y1 = b.get("y", 0) - self.y0, b.get("y", 0) - self.y0 + b.get("height", 0)
            if n["type"] in CONTAINERS | SHAPES and y0 <= 0 and y1 <= 60 and b.get("width", 0) > 0.8 * self.frame["absoluteBoundingBox"]["width"]:
                top = max(top, y1)
        return top

    def chrome(self, n, box):
        """In the phone's own status bar, or its home indicator."""
        if not self.cut and self.size == "desktop":
            return False
        if box[3] <= 1:                            # above the content (box is already moved up by the bar)
            return True
        return box[3] - box[1] <= 6 and box[1] > self.H - 20 and box[2] - box[0] < 200

    # ----- looks -----
    def look(self, n, box):
        fill = fill_of(n)
        st = {}
        if fill and not fill.get("radial") and not fill.get("image"):
            st.update({k: v for k, v in fill.items() if k in ("bg", "bg2", "angle")})
        st.update(stroke_of(n) or {})
        st.update(shadow_of(n) or {})
        if st:
            r = radius_of(n, box)
            if r:
                st["radius"] = r
        return st

    def text_look(self, n):
        st = n.get("style") or {}
        fills = paints(n)
        rgb, a = colour(fills[-1]["color"], fills[-1].get("opacity", 1) * n.get("opacity", 1)) if fills and fills[-1]["type"] == "SOLID" else ((20, 20, 20), 1)
        look = {"color": hex8(rgb, a), "px": max(6, round(float(st.get("fontSize") or 14))), "bold": (st.get("fontWeight") or 400) >= 600}
        if self.fonts.get(st.get("fontFamily")):
            look["font"] = self.fonts[st["fontFamily"]]      # the design's typeface: Arial wraps a 64 px heading a line sooner
        return look

    @staticmethod
    def words(n):
        if n["type"] == "TEXT":
            return (n.get("characters") or "").strip()
        for k in descend(n):
            if k["type"] == "TEXT" and visible(k) and (k.get("characters") or "").strip():
                return k["characters"].strip()
        return n.get("name", "")

    # ----- building -----
    def build(self):
        """-> the page flex Node."""
        root = self.frame
        page = self.container(root, page=True)
        self.ids.taken.discard(page.id)
        page.id = PAGE[self.size]
        self.ids.taken.add(page.id)
        page.attrs.pop("skin", None)                     # the frame's fill is the form's own skin
        page.attrs.update({"w": "100%", "top": "0dp", "left": "0dp"})
        if page.attrs.get("layout") == "free":
            page.attrs["h"] = dp(self.H)
        else:
            page.attrs["h"] = "preferred"
        return page

    def node(self, n):
        """-> (Node, figma node, box) or None for what is not drawn."""
        if not visible(n) or blurred(n) or n.get("isMask"):
            return None
        box = self.box(n)
        if self.chrome(n, box):
            return None
        t = n["type"]
        if t == "TEXT":
            return self.label(n, box) if (n.get("characters") or "").strip() else None
        fill = fill_of(n)
        w, h = box[2] - box[0], box[3] - box[1]
        kids = [k for k in n.get("children") or [] if visible(k)]
        if fill and fill.get("radial") and not texts_in(n):
            return None                                   # a soft glow: a build cannot draw a radial gradient
        if (fill and fill.get("image")) or is_icon(n, box):
            return self.image(n, box)
        if t in VECTORS:
            return None
        if t in CONTAINERS and kids:
            reg = self.region(n, box)
            if reg:
                decision = self.decisions.get(n["id"], "image")
                reg["decision"] = decision
                self.regions.append(reg)
                if decision != "widgets":
                    return self.as_picture(n, box, reg)
        style = self.look(n, box)
        if not kids:
            if not style and not (n.get("layoutSizingHorizontal") or n.get("layoutSizingVertical")):
                return None
            node = Node("flex", self.ids.make("flx", n.get("name") or "Panel", SUFFIX[self.size]), attrs={"layout": "free"})
            if style:
                node.attrs["skin"] = self.skin("FlexContainer", style)
            self.counts["containers"] += 1
            return node, n, box
        # a box with one text and nothing else that looks like a button: a Button
        texts = [k for k in descend(n) if k["type"] == "TEXT" and visible(k) and (k.get("characters") or "").strip()]
        others = [k for k in descend(n) if visible(k) and k["type"] not in ("TEXT",) and k["type"] not in CONTAINERS]
        if style and (style.get("bg") or style.get("border")) and len(texts) == 1 and not others and h <= 72 and \
                n.get("primaryAxisAlignItems") == "CENTER" and len((texts[0].get("characters") or "").split()) <= 4:
            return self.button(n, box, style, texts[0])
        return self.container(n, style=style)

    def label(self, n, box):
        # line breaks the designer typed stay (Visualizer keeps them in a label with a width: konyui.js pre-wrap)
        raw = (n.get("characters") or "").replace("\u2028", "\n").replace("\r", "")
        text = "\n".join(re.sub(r"[ \t\u00a0]+", " ", ln).strip() for ln in raw.split("\n")).strip()
        st = n.get("style") or {}
        line = float(st.get("lineHeightPx") or float(st.get("fontSize") or 14) * 1.2)
        runs = Layers.runs(None, n, st) if (box[3] - box[1]) < 1.6 * line else []
        if len(runs) > 1:
            # one line in two styles ("Step 1 of 5" bold + "· Contact details" grey): a label per style, side by side
            row = Node("flex", self.ids.make("flx", text, SUFFIX[self.size]), attrs={"layout": "horizontal"})
            row.lines = 1
            for r in runs:
                words = re.sub(r"\s+", " ", r["text"]).strip()
                if not words:
                    continue
                rgb, a = colour(r["fills"][-1]["color"], r["fills"][-1].get("opacity", 1)) if r["fills"] and r["fills"][-1].get("type") == "SOLID" else ((20, 20, 20), 1)
                look = {"color": hex8(rgb, a), "px": max(6, round(r["px"])), "bold": r["bold"]}
                if self.fonts.get(st.get("fontFamily")):
                    look["font"] = self.fonts[st["fontFamily"]]
                lab = Node("label", self.ids.make("lbl", words, SUFFIX[self.size]),
                           attrs={"text": words, "skin": self.skin("Label", look), "w": "preferred", "h": dp(box[3] - box[1]), "align": 4,
                                  "top": "0dp", "left": "0dp" if not row.children else f"{round(0.28 * r['px'])}dp"})
                row.children.append(lab)
                self.counts["labels"] += 1
            return row, n, box
        look = self.text_look(n)
        node = Node("label", self.ids.make("lbl", text, SUFFIX[self.size]), attrs={"text": text, "skin": self.skin("Label", look)})
        node.figma_text = True
        auto = st.get("textAutoResize") or "NONE"
        lines = max(1, round((box[3] - box[1]) / max(1.0, float(st.get("lineHeightPx") or look["px"] * 1.2))))
        align_x = {"LEFT": 0, "CENTER": 1, "RIGHT": 2, "JUSTIFIED": 0}.get(st.get("textAlignHorizontal", "LEFT"), 0)
        node.lines = lines
        node.breaks = "\n" in text
        if auto == "WIDTH_AND_HEIGHT" or lines == 1:
            node.attrs["align"] = 4 + align_x                # middle row: text centred in the line Figma drew
        else:
            node.attrs["align"] = 1 + align_x                # top row: lines run down from the top
        self.counts["labels"] += 1
        return node, n, box

    def button(self, n, box, style, t):
        look = {**style, **self.text_look(t)}
        text = re.sub(r"\s+", " ", t["characters"]).strip()
        node = Node("button", self.ids.make("btn", text, SUFFIX[self.size]), attrs={"text": text, "skin": self.skin("Button", look), "align": 5})
        self.counts["buttons"] += 1
        return node, n, box

    def image(self, n, box):
        name = f"fig{hashlib.sha1(f'{self.key}:{n['id']}:box'.encode()).hexdigest()[:10]}.png"
        self.icons[n["id"]] = name
        self.counts["images"] += 1
        if name in self.images:
            node = Node("image", self.ids.make("img", n.get("name") if n.get("name") not in ("Icon", "Vector", "Frame") else "Icon", SUFFIX[self.size]),
                        attrs={"src": name})
        else:       # not exported (Figma's limit): an empty box of its size keeps the layout right
            node = Node("flex", self.ids.make("flx", "Icon", SUFFIX[self.size]), attrs={"layout": "free"})
            self.notes.append(f"icon {n.get('name', '')} not exported yet")
        return node, n, box

    def field_value(self, kid, node):
        """A bordered field's value text -> a TextBox (or a Dropdown when a chevron sits beside it)."""
        return node

    # ----- what Visualizer cannot draw: a picture instead (2026-12-03) -----
    def region(self, n, box):
        """A part of the design Visualizer cannot draw faithfully, or None. -> {id, name, kind, reasons, ...}
          illustration  layers laid over each other with no layout, plus see-through, clipped or glowing shapes (the
                        Welcome debit card): the whole part becomes one picture of its drawn size
          background    soft glows, blur or masks behind real content (the onboarding sidebar): the content stays as
                        widgets, the decoration becomes the container's background picture"""
        w, h = box[2] - box[0], box[3] - box[1]
        if w < 120 or h < 80 or n is self.frame:
            return None
        kids = [k for k in n.get("children") or [] if visible(k)]
        desc = [d for d in descend(n) if visible(d)]
        texts = [d for d in desc if d["type"] == "TEXT" and (d.get("characters") or "").strip()]
        reasons = []
        glow = [d for d in [n, *desc] if any(p.get("type") in ("GRADIENT_RADIAL", "GRADIENT_ANGULAR", "GRADIENT_DIAMOND") and p.get("visible", True)
                                             for p in d.get("fills") or []) and (d.get("absoluteBoundingBox") or {}).get("width", 0) >= 60]
        blur = [d for d in [n, *desc] if any(e.get("visible", True) and e.get("type") in ("LAYER_BLUR", "BACKGROUND_BLUR") for e in d.get("effects") or [])]
        odd = [d for d in desc if d.get("isMask") or abs(d.get("rotation") or 0) > 0.01 or d.get("blendMode") not in (None, "PASS_THROUGH", "NORMAL")]
        free = n.get("layoutMode") not in ("HORIZONTAL", "VERTICAL")
        boxes = [self.box(k) for k in kids]
        overlaps = 0
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                iw, ih = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
                small = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
                if iw > 0 and ih > 0 and small > 0 and iw * ih > 0.15 * small:
                    overlaps += 1
        clipped = []
        for d in [n, *desc]:
            if d.get("clipsContent") and d["type"] in CONTAINERS:
                db = d.get("absoluteBoundingBox") or {}
                for c in d.get("children") or []:
                    cb = c.get("absoluteBoundingBox") or {}
                    if visible(c) and cb and db and c["type"] != "TEXT" and (cb["x"] < db["x"] - 4 or cb["y"] < db["y"] - 4
                            or cb["x"] + cb["width"] > db["x"] + db["width"] + 4 or cb["y"] + cb["height"] > db["y"] + db["height"] + 4):
                        clipped.append(c)
        see_through = [d for d in [*kids, *desc] if d["type"] in CONTAINERS | SHAPES and d.get("opacity", 1) < 0.95 and fill_of(d)]
        if glow:
            reasons.append("soft glows (radial gradients)")
        if blur:
            reasons.append("blur")
        if odd:
            reasons.append("masks, rotation or blend modes")
        if free and overlaps >= 2:
            reasons.append(f"{overlaps} layers laid over each other with no layout")
        if clipped:
            reasons.append(f"{len(clipped)} shapes cut off by an edge")
        if see_through:
            reasons.append("see-through layers")
        page_area = (self.frame["absoluteBoundingBox"]["width"]) * self.H
        composition = free and overlaps >= 2 and (clipped or see_through or glow or blur)
        decorative = [k for k in kids if k["type"] != "TEXT" and not texts_in(k) and not is_icon(k, self.box(k))]
        # a picture may hold only decoration: short words (a card's "SARA AL MANSOORI", "•••• 2048"), no sentence and
        # nothing to press. Real content (an offer with its "View offer", a header's "Save & exit") stays as widgets.
        def buttonish(d):
            if d["type"] not in CONTAINERS or not (fill_of(d) or stroke_of(d)):
                return False
            ts = [x for x in descend(d) if x["type"] == "TEXT" and visible(x)]
            b = d.get("absoluteBoundingBox") or {}
            return len(ts) == 1 and b.get("height", 99) <= 72 and len((ts[0].get("characters") or "").split()) <= 4 and                 (d.get("primaryAxisAlignItems") == "CENTER" or d.get("counterAxisAlignItems") == "CENTER")
        decor_only = len(texts) <= 10 and all(len(t["characters"].strip()) <= 25 for t in texts) and not any(buttonish(d) for d in desc)
        holds_it = any(d is k or d in list(descend(k)) for k in decorative for d in glow + blur + odd + clipped + see_through)
        if (composition or odd) and decor_only and w * h < 0.6 * page_area:
            kind = "illustration"
        elif (glow or blur or odd or composition) and texts and decorative and holds_it:
            kind = "background"
        else:
            return None
        return {"id": n["id"], "name": n.get("name", ""), "kind": kind, "reasons": reasons, "size": self.size,
                "w": round(w), "h": round(h), "x": round(box[0]), "y": round(box[1]), "texts": [t["characters"].strip()[:30] for t in texts[:6]],
                "decor": [k["id"] for k in decorative] if kind == "background" else []}

    def as_picture(self, n, box, reg):
        pic = self.pictures.get(n["id"])
        if reg["decision"].startswith("upload:"):
            pic = reg["decision"][7:]
        reg["picture"] = pic
        if reg["kind"] == "illustration":
            node = Node("flex", self.ids.make("flx", (n.get("name") if n.get("name") not in ("Container", "Frame", "Group") else "") or self.words(n) + " Picture",
                                              SUFFIX[self.size]), attrs={"layout": "free"})
            if pic:
                node.attrs["skin"] = self.skin("FlexContainer", {"image": pic})
            else:
                self.notes.append(f"{reg['name']}: no picture yet, an empty box of its size")
            self.counts["containers"] += 1
            self.counts["pictures"] = self.counts.get("pictures", 0) + 1
            return node, n, box
        # background: the content as widgets, the decoration as the container's background picture
        got = self.container(n, skip=set(reg["decor"]), skin_look={"image": pic, **({"radius": radius_of(n, box)} if radius_of(n, box) else {})} if pic else None)
        self.counts["pictures"] = self.counts.get("pictures", 0) + 1
        return got

    def container(self, n, page=False, style=None, skip=(), skin_look=None):
        self.counts["containers"] += 1
        box = self.box(n)
        style = self.look(n, box) if style is None else style
        if skin_look:
            style = {}                       # the picture holds the look (its fill, glows and all)
        mode = n.get("layoutMode") if n.get("layoutMode") in ("HORIZONTAL", "VERTICAL") else None
        name_src = self.words(n)
        node = Node("flex", self.ids.make("flx", name_src, SUFFIX[self.size]))
        if style and not page:
            node.attrs["skin"] = self.skin("FlexContainer", style)
        if skin_look:
            node.attrs["skin"] = self.skin("FlexContainer", skin_look)
        if n.get("clipsContent") and not page:
            node.attrs["clip"] = True
        kids = []
        for k in n.get("children") or []:
            if k.get("id") in skip:
                continue
            got = self.node(k)
            if got:
                kids.append(got)
        if not kids:
            node.attrs["layout"] = "free"
            return (node, n, box) if not page else node
        # a field: a bordered box holding a small caption and a bigger value -> the value becomes an input
        if style.get("border") and not page:
            self.make_field(kids)
        absolute = any(k[1].get("layoutPositioning") == "ABSOLUTE" for k in kids)
        fills = [k for k in kids if (k[1].get("layoutSizingHorizontal") == "FILL")]
        layout = {"HORIZONTAL": "horizontal", "VERTICAL": "vertical"}.get(mode, "free")
        if mode and not absolute:
            self.counts["auto"] += 1
        if absolute:
            layout = "free"
            self.notes.append(f"{n.get('name', '')}: absolute children, laid out free")
        node.space_between = mode == "HORIZONTAL" and n.get("primaryAxisAlignItems") == "SPACE_BETWEEN" and len(kids) == 2
        if mode == "HORIZONTAL" and not absolute and (node.space_between or (len(fills) == 1 and len(kids) > 1)):
            layout = "free"       # space-between: the last one pinned right; one child filling what the others leave: left + right
        if layout == "free":
            self.counts["free"] += 1
        node.attrs["layout"] = layout
        node.children = [k[0] for k in kids]
        # a row hugging its content while children fill it is circular in Visualizer (a % of a width the children make):
        # it collapses. Such a row keeps the width it was drawn at.
        node.fill_kids = layout == "horizontal" and bool(fills)
        # rows and columns without a look of their own hug their content, whatever height the design fixed: a text
        # that wraps on a narrower screen then pushes what follows down instead of running over it. Cards keep theirs.
        vs = n.get("layoutSizingVertical") or "FIXED"
        centred = (mode == "HORIZONTAL" and n.get("counterAxisAlignItems") == "CENTER") or (mode == "VERTICAL" and n.get("primaryAxisAlignItems") == "CENTER")
        node.hugs = layout in ("vertical", "horizontal") and not (style and layout == "horizontal") and (
            vs == "HUG" or (vs == "FIXED" and not centred))
        # a fixed height the design gave (an 88 px header, a 75 px step row) stays as the least it can be
        node.min_h = vs == "FIXED" and node.hugs
        self.place(n, box, layout, mode, kids, node)
        return (node, n, box) if not page else node

    def make_field(self, kids):
        texts = []
        for node, fn, box in kids:
            for d in [fn, *descend(fn)]:
                if d["type"] == "TEXT" and visible(d):
                    texts.append(d)
        if len(texts) != 2:
            return
        # the caption is the input's label: a frame named "Label" holds it (an HTML <label>); a card with a small
        # overline and a bigger line ("YOU'RE OPENING / Standard Savings") is not an input
        labels = [d for node, fn, box in kids for d in [fn, *descend(fn)] if d["type"] in CONTAINERS and d.get("name", "").strip().lower() == "label"]
        if not labels or not any(t is d or t in list(descend(lb)) for lb in labels for t in texts for d in [t]):
            return
        cap, val = sorted(texts, key=lambda d: (d.get("absoluteBoundingBox") or {}).get("y", 0))
        cpx, vpx = (cap.get("style") or {}).get("fontSize") or 14, (val.get("style") or {}).get("fontSize") or 14
        if not (cpx < vpx and cpx <= 13):
            return
        # a dropdown: a bare small icon (no box of its own) right of the value; a tick in a filled circle is not one
        vb = self.box(val)
        chevron = any((node.type == "image" or node.id.startswith("flxIcon")) and box[0] >= vb[2] and box[2] - box[0] <= 24
                      and not fill_of(fn) for node, fn, box in kids) or any(CHEVRON.search(d.get("name", "")) for node, fn, box in kids for d in [fn, *descend(fn)])
        self.convert_value(kids, val, "listbox" if chevron else "textbox")

    def convert_value(self, kids, val, kind):
        for i, (node, fn, box) in enumerate(kids):
            if fn is val:
                text = node.attrs["text"]
                look = self.text_look(val)
                prefix = "lst" if kind == "listbox" else "tbx"
                new = Node(kind, self.ids.make(prefix, text, SUFFIX[self.size]))
                new.attrs["skin"] = self.skin("ListBox" if kind == "listbox" else "TextField", {"bg": "ffffff00", **look})
                new.attrs["pad"] = [0, 0, 0, 0]          # the words start where Figma has them, not after the input's padding
                if kind == "listbox":
                    new.attrs["placeholder"] = text
                else:
                    new.attrs["text"] = text
                new.lines = 1
                # already placed inside its container: keep the place, take the width it had to grow in
                for k in ("top", "left", "cx", "cy", "right"):
                    if k in node.attrs:
                        new.attrs[k] = node.attrs[k]
                if "h" in node.attrs:
                    new.attrs["h"] = node.attrs["h"]
                if node.attrs.get("w"):
                    new.attrs["w"] = "100%" if node.attrs["w"] == "preferred" else node.attrs["w"]
                kids[i] = (new, fn, box)
                self.counts["inputs"] += 1
                self.counts["labels"] -= 1
                return True
            if node.children:
                sub = [(c, f, b) for c, f, b in getattr(node, "built", [])]
                if sub and self.convert_value(sub, val, kind):
                    node.children = [c for c, f, b in sub]
                    node.built = sub
                    return True
        return False

    # ----- sizes and places -----
    def place(self, n, pbox, layout, mode, kids, node):
        node.built = kids
        pw, ph = pbox[2] - pbox[0], pbox[3] - pbox[1]
        cross = n.get("counterAxisAlignItems") or "MIN"
        p_fixed_h = not getattr(node, "hugs", False)
        prev = None
        for child, fn, box in kids:
            a = child.attrs
            self._pbox = pbox
            self._pnode = n
            self.sizing(child, fn, box, pw, ph, layout, mode)
            x, y = box[0] - pbox[0], box[1] - pbox[1]
            if layout == "vertical":
                a["top"] = dp(box[1] - (prev[3] if prev else pbox[1]))
                if cross == "CENTER" and fn.get("layoutSizingHorizontal") != "FILL" and abs((box[0] + box[2]) / 2 - (pbox[0] + pbox[2]) / 2) < 2:
                    a["cx"] = "50%"
                else:
                    a["left"] = dp(x)
            elif layout == "horizontal":
                a["left"] = dp(box[0] - (prev[2] if prev else pbox[0]))
                if cross == "CENTER" and p_fixed_h and abs((box[1] + box[3]) / 2 - (pbox[1] + pbox[3]) / 2) < 2:
                    a["cy"] = "50%"
                else:
                    a["top"] = dp(y)
            else:
                a["top"] = dp(y)
                if getattr(node, "space_between", False) and child is kids[-1][0]:
                    a["right"] = dp(pbox[2] - box[2])
                    if a.get("w") == "preferred":
                        a["w"] = dp(box[2] - box[0] + (4 if child.type == "label" else 0))   # right is ignored on a preferred width
                elif getattr(node, "space_between", False) and child is not kids[0][0] and abs((box[0] + box[2]) / 2 - (pbox[0] + pbox[2]) / 2) < 8:
                    a["cx"] = "50%"
                else:
                    self.free_x(child, fn, box, pbox, len(kids))
            # a centre the design did not ask for is cleared: the project's widget defaults carry them (AvenzaBank's
            # buttons have centerY 50%: in a column Visualizer then put a step's number 94 px down)
            a.setdefault("cx", "unset")
            a.setdefault("cy", "unset")
            prev = box
        # a column that hugs its content ends at its last child in Visualizer: its bottom padding as a spacer
        if layout == "vertical" and getattr(node, "hugs", False) and kids:
            gap = pbox[3] - max(b[3] for _c, _f, b in kids)
            if gap >= 2:
                sp = Node("flex", self.ids.make("flx", "End", SUFFIX[self.size]), attrs={"layout": "free", "w": "100%", "h": dp(gap), "top": "0dp", "left": "0dp"})
                node.children.append(sp)

    def free_x(self, child, fn, box, pbox, count):
        a = child.attrs
        pw = pbox[2] - pbox[0]
        x, right = box[0] - pbox[0], pbox[2] - box[2]
        h = (fn.get("constraints") or {}).get("horizontal", "LEFT")
        sizing = fn.get("layoutSizingHorizontal")
        if sizing == "FILL" or h in ("LEFT_RIGHT", "SCALE"):
            # stretches with its parent: anchored both sides (Visualizer's free layout sizes it from left and right)
            a["left"], a["right"] = dp(x), dp(right)
            a["w"] = DELETE
        elif h in ("RIGHT", "MAX") or (count == 2 and x > pw / 2 and right < x):
            a["right"] = dp(right)
            if a.get("w") == "preferred":
                a["w"] = dp(box[2] - box[0])             # Visualizer ignores right on a preferred width
        elif h == "CENTER" and abs((box[0] + box[2]) / 2 - (pbox[0] + pbox[2]) / 2) < 2:
            a["cx"] = "50%"
        else:
            a["left"] = dp(x)

    @staticmethod
    def pct_kids(node):
        """Children sized as a share of it (fill, or % to narrow with the screen): it cannot also size to them (circular
        in Visualizer: the row collapses). It keeps the width it was drawn at."""
        return node.type == "flex" and any(isinstance(c.attrs.get("w"), str) and c.attrs["w"].endswith("%") for c in node.children)

    def sizing(self, child, fn, box, pw, ph, layout, mode):
        a = child.attrs
        w, h = box[2] - box[0], box[3] - box[1]
        hs = fn.get("layoutSizingHorizontal") or "FIXED"
        vs = fn.get("layoutSizingVertical") or "FIXED"
        t = child.type
        if t == "image" or (t == "flex" and child.id.startswith("flxIcon")):
            a["w"], a["h"] = dp(w), dp(h)
            return
        # width. A frame is drawn at one width (1440 / 768 / 390) but its page shows down to 1025 / 641 / 360: what
        # takes over half its parent is a share of it (a % width) so it narrows with the screen; small things keep dp.
        # Visualizer wraps a label only when it has a width: a long text gets one, so it wraps instead of running off.
        # a parent that hugs this text is as wide as the text: "wide" there says nothing (and a % of it is circular)
        parent_hugs = (getattr(self, "_pnode", None) or {}).get("layoutSizingHorizontal") == "HUG" and layout != "free"
        wide = pw > 0 and w > 0.5 * pw and not (t == "label" and parent_hugs)
        if hs == "FILL":
            a["w"] = pct(w, pw)
        lines = getattr(child, "lines", 1)
        # a long one-line text across its column may wrap on a narrower screen; a short one exactly as wide as its
        # parent ("Account opened" in a 112 px column) stays on its line (a % with no slack wrapped it in Live Preview)
        long_line = t == "label" and lines == 1 and pw > 0 and w > 0.7 * pw and w > 240 and not parent_hugs
        if hs == "FILL":
            a["w"] = pct(w, pw)
        elif t == "label" and getattr(child, "breaks", False):
            # lines broken by the designer: a width (so Visualizer keeps the breaks) with room for the font
            room = pw - (box[0] - self._pbox[0])
            a["w"] = pct(min(room, w * 1.1 + 4), pw) if wide else dp(min(room, w * 1.1 + 4))
        elif t == "label" and long_line:
            # room for Arial (wider than the design's font) up to the parent's edge, and it may wrap on a narrower screen
            room = pw - (box[0] - getattr(self, "_pbox", box)[0]) if hasattr(self, "_pbox") else pw
            a["w"] = pct(min(max(w, room), w * 1.1 + 4), pw)
        elif hs == "HUG" and t == "label" and lines == 1:
            # Visualizer's runtime sizes only texts and images to their content: a FlexContainer without a width is 100%
            # of its parent (konywidget.js _getDefaultWidth). A container always gets its drawn width (below).
            a["w"] = "preferred"
        elif wide and t != "button":
            a["w"] = pct(w + (2 if t == "label" else 0), pw)
        else:
            a["w"] = dp(w + (2 if t == "label" else 0))
        # height
        if t == "label":
            if lines > 1 or long_line or getattr(child, "breaks", False):
                a["h"], a["minh"] = "preferred", dp(h)
                if long_line:
                    a["align"] = a.get("align", 4) - 3 if a.get("align", 4) >= 4 else a.get("align", 1)   # top row once it may wrap
            else:
                a["h"] = dp(h)
        elif t in ("textbox", "listbox", "button"):
            a["h"] = dp(h)
        elif t == "flex" and getattr(child, "hugs", False):
            a["h"] = "preferred"
            if getattr(child, "min_h", False):
                a["minh"] = dp(h)
        else:
            a["h"] = dp(h)


def build(frames, key, skin, images, form_id, fonts=None, pictures=None, decisions=None):
    """frames: [(size, figma frame)] widest first. skin(wType, look) -> skin name. images: names on disk.
    -> (form Node, report)"""
    ids = Ids()
    root = Node("form", form_id)
    main = Node("flex", "flxMain", attrs={"layout": "free", "w": "100%", "h": "100%"})
    root.children = [main]
    pages, report = [], {"sizes": {}, "icons": {}, "notes": [], "regions": []}
    for size, frame in frames:
        pg = Page(frame, size, key, ids, skin, images, fonts, pictures, decisions)
        page = pg.build()
        if size == frames[0][0]:
            fill = fill_of(frame)
            if fill and fill.get("bg"):
                root.attrs["skin"] = skin("Form", {k: v for k, v in fill.items() if k in ("bg", "bg2", "angle")})
        pages.append((size, page))
        report["sizes"][size] = {**pg.counts, "cut": round(pg.cut), "frame": frame.get("name", "")}
        report["icons"].update(pg.icons)
        report["regions"] += pg.regions
        report["notes"] += [f"{size}: {x}" for x in pg.notes[:20]]
    order = [s for s, _p in pages]
    sizes = ("desktop", "tablet", "mobile")
    for i, (size, page) in enumerate(pages):
        end = sizes.index(order[i + 1]) if i + 1 < len(order) else len(sizes)
        covers = sizes[sizes.index(size):end]
        if size != "desktop":
            page.attrs["visible"] = False
        for b, code in (("tablet", "b2"), ("mobile", "b3")):
            if b in covers and size != "desktop":
                page.attrs[f"{code}.visible"] = True
            elif b not in covers and size == "desktop":
                page.attrs[f"{code}.visible"] = False
        main.children.append(page)
    return root, report
