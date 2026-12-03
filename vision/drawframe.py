"""A picture of a Figma frame drawn from its own layers, for when Figma will not export one (its rate limit).

Compare with Figma and the pixel check need a picture of the frame. Before this (2026-12-01) a paused token gave a
plain sheet of the frame's colour, and Compare showed an empty Figma side. The layers hold nearly everything a
picture needs: boxes, fills (solid, linear and radial gradients), borders, corners, shadows, clipping and the text
with its font, size, weight, colour, spacing and alignment. Icons are vectors with no outline in the file: they come
from icons Figma exported before, else stay out.

    draw(frame, pics, out_png) -> True when drawn.  pics: {layer id: png path}
"""
import html
import json
import pathlib
import subprocess

HERE = pathlib.Path(__file__).parent


def _rgba(c, opacity=1.0):
    a = c.get("a", 1) * opacity
    return f"rgba({round(c['r'] * 255)},{round(c['g'] * 255)},{round(c['b'] * 255)},{a:.3f})"


def _visible(paints):
    return [p for p in paints or [] if p.get("visible", True) and p.get("opacity", 1) > 0.01]


def _gradient(p):
    stops = ", ".join(f"{_rgba(s['color'], p.get('opacity', 1))} {s['position'] * 100:.1f}%" for s in p.get("gradientStops") or [])
    if not stops:
        return None
    if p["type"] == "GRADIENT_LINEAR":
        h = p.get("gradientHandlePositions") or [{"x": 0.5, "y": 0}, {"x": 0.5, "y": 1}]
        import math
        dx, dy = h[1]["x"] - h[0]["x"], h[1]["y"] - h[0]["y"]
        angle = (math.degrees(math.atan2(dx, -dy)) + 360) % 360       # CSS: 0deg = to top, clockwise
        return f"linear-gradient({angle:.0f}deg, {stops})"
    return f"radial-gradient(closest-side, {stops})"


def _backgrounds(n, pics):
    layers = []
    for p in reversed(_visible(n.get("fills"))):        # Figma's last fill is on top; CSS's first is on top
        if p["type"] == "SOLID":
            layers.append(f"linear-gradient({_rgba(p['color'], p.get('opacity', 1))}, {_rgba(p['color'], p.get('opacity', 1))})")
        elif p["type"].startswith("GRADIENT"):
            g = _gradient(p)
            if g:
                layers.append(g)
        elif p["type"] == "IMAGE":
            src = pics.get(n["id"])
            layers.append(f"url('{pathlib.Path(src).as_uri()}') center/cover no-repeat" if src else "linear-gradient(#e5e7eb, #e5e7eb)")
    return ", ".join(layers)


def _radius(n):
    r = n.get("rectangleCornerRadii")
    if r:
        return " ".join(f"{v}px" for v in r)
    return f"{n['cornerRadius']}px" if n.get("cornerRadius") else ""


def _node(n, parent_box, pics):
    if not n.get("visible", True) or n.get("opacity", 1) <= 0.01:
        return ""
    b = n.get("absoluteBoundingBox")
    if not b:
        return ""
    st = [f"left:{b['x'] - parent_box['x']:.1f}px", f"top:{b['y'] - parent_box['y']:.1f}px",
          f"width:{b['width']:.1f}px", f"height:{b['height']:.1f}px"]
    if n.get("opacity", 1) < 1:
        st.append(f"opacity:{n['opacity']:.3f}")
    blur = [e for e in n.get("effects") or [] if e.get("visible", True) and e.get("type") == "LAYER_BLUR"]
    if blur:
        st.append(f"filter:blur({blur[0].get('radius', 0) / 2:.1f}px)")     # Figma's blur radius is about twice CSS's
    if _radius(n):
        st.append(f"border-radius:{_radius(n)}")
    shadows = []
    for e in n.get("effects") or []:
        if e.get("visible", True) and e["type"] in ("DROP_SHADOW", "INNER_SHADOW"):
            o = e.get("offset") or {"x": 0, "y": 0}
            shadows.append(f"{'inset ' if e['type'] == 'INNER_SHADOW' else ''}{o['x']}px {o['y']}px {e.get('radius', 0)}px {e.get('spread', 0)}px {_rgba(e['color'])}")
    if n["type"] == "TEXT":
        s = n.get("style") or {}
        fill = next(iter(_visible(n.get("fills"))), None)
        st += [f"font-family:'{s.get('fontFamily', 'Inter')}', Inter, 'Segoe UI', Arial, sans-serif",
               f"font-size:{s.get('fontSize', 14)}px", f"font-weight:{s.get('fontWeight', 400)}",
               f"letter-spacing:{s.get('letterSpacing', 0)}px", f"line-height:{s.get('lineHeightPx') or s.get('fontSize', 14) * 1.2}px",
               f"text-align:{(s.get('textAlignHorizontal') or 'LEFT').lower().replace('justified', 'justify')}",
               "white-space:" + ("pre" if s.get("textAutoResize") == "WIDTH_AND_HEIGHT" else "pre-wrap"), "overflow-wrap:break-word"]
        if s.get("italic"):
            st.append("font-style:italic")
        if s.get("textCase") == "UPPER":
            st.append("text-transform:uppercase")
        if fill and fill["type"] == "SOLID":
            st.append(f"color:{_rgba(fill['color'], fill.get('opacity', 1))}")
        valign = {"CENTER": "center", "BOTTOM": "flex-end"}.get(s.get("textAlignVertical"), "flex-start")
        st.append(f"display:flex;flex-direction:column;justify-content:{valign}")
        if shadows:
            st.append("text-shadow:" + ", ".join(x.replace("inset ", "") for x in shadows))
        return f'<div style="{";".join(st)}"><span>{html.escape(n.get("characters", ""))}</span></div>'
    if n["id"] in pics:      # an icon or picture Figma exported before
        st.append("object-fit:fill")
        return f'<img src="{pathlib.Path(pics[n["id"]]).as_uri()}" style="{";".join(st)}">'
    bg = _backgrounds(n, pics)
    if bg:
        st.append(f"background:{bg}")
    stroke = next(iter(_visible(n.get("strokes"))), None)
    if stroke and stroke["type"] == "SOLID" and n.get("strokeWeight") and n["type"] != "VECTOR":
        w = n["strokeWeight"]
        colour = _rgba(stroke["color"], stroke.get("opacity", 1))
        shadows.append(f"inset 0 0 0 {w}px {colour}" if n.get("strokeAlign", "INSIDE") == "INSIDE" else f"0 0 0 {w}px {colour}")
    if shadows:
        st.append("box-shadow:" + ", ".join(shadows))
    if n.get("clipsContent"):
        st.append("overflow:hidden")
    kids = "".join(_node(k, b, pics) for k in n.get("children") or [])
    return f'<div style="{";".join(st)}">{kids}</div>'


def page(frame, pics):
    b = frame["absoluteBoundingBox"]
    root = _node({**frame, "absoluteBoundingBox": b}, b, pics)
    return ("<!doctype html><meta charset='utf-8'><style>*{box-sizing:border-box;margin:0;padding:0}"
            "body{width:%dpx;height:%dpx;overflow:hidden;position:relative}div,img{position:absolute}span{position:static}"
            "div>span{display:block}</style><body>%s</body>" % (round(b["width"]), round(b["height"]), root))


def draw(frame, pics, out_png, scale=1):
    """Render the page in headless Chrome at the frame's size (scale 2: twice the pixels, for a sharp picture in a
    form). -> True when the picture was written."""
    out_png = pathlib.Path(out_png)
    html_path = out_png.with_suffix(".html")
    html_path.write_text(page(frame, pics), encoding="utf-8")
    b = frame["absoluteBoundingBox"]
    done = subprocess.run(["node", str(HERE / "shot.mjs"), str(html_path), str(out_png), str(round(b["width"])), str(round(b["height"])), str(scale)],
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    return done.returncode == 0 and out_png.exists()


def blank(png):
    """True for a picture of one colour: the placeholder saved when Figma would not export the frame."""
    from PIL import Image
    try:
        with Image.open(png) as im:
            return im.convert("RGB").resize((64, 64)).getcolors(maxcolors=2) is not None and \
                len(im.convert("RGB").resize((64, 64)).getcolors(maxcolors=2)) == 1
    except OSError:
        return False


if __name__ == "__main__":      # python drawframe.py <frame json> <out png>
    import sys
    draw(json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")), {}, sys.argv[2])
