"""Project skins for the preview (as CSS) and for spoken style words (heading, subheading, ...).

Visualizer skin JSON, as verified on AvenzaBank (2026-10-30):
  colours are RRGGBBAA hex (AA = opacity, ff opaque, 00 transparent);
  desktop web font size is desktopweb.font_size as a percentage of 16 px
  (sknlblDescription5b6b7a20px = 125 -> 20 px, sknlblAvenza0f223337pxBold = 231 -> 37 px);
  border_style "rc" is rounded corners, "custom" uses border_radius (px).
"""
import collections
import json

from vcp.sm_io import read_json, read_sm


def _rgba(hexa):
    if not isinstance(hexa, str) or len(hexa) != 8:
        return None
    r, g, b, a = (int(hexa[i:i + 2], 16) for i in (0, 2, 4, 6))
    return f"rgba({r},{g},{b},{round(a / 255, 3)})"


def _dark(hexa):
    """True for a dark, neutral text colour: relative luminance below 0.45 and little colour cast
    (navy, slate, grey, black), so headings and body text are not the red or blue accent styles."""
    if not isinstance(hexa, str) or len(hexa) != 8:
        return False
    r, g, b = (int(hexa[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.45 and max(r, g, b) - min(r, g, b) < 0.25


def font_px(skin):
    size = (skin.get("desktopweb") or {}).get("font_size") or skin.get("font_size")
    return round(size * 16 / 100) if isinstance(size, (int, float)) else None


def to_css(skin):
    css = {}
    bg = skin.get("background_color")
    if skin.get("bg_type") == "ms_gradient" and isinstance(bg, dict) and bg.get("colors"):
        stops = [f"{_rgba(c) or 'transparent'} {bg['cs'][i] if bg.get('cs') else 100 * i // max(1, len(bg['colors']) - 1)}%" for i, c in enumerate(bg["colors"])]
        css["background"] = f"linear-gradient({bg.get('angle', 180)}deg, {', '.join(stops)})"
    elif bg and _rgba(bg):
        css["background"] = _rgba(bg)
    sh = (skin.get("desktopweb") or {}).get("shadow") or skin.get("shadow")
    if isinstance(sh, dict) and _rgba(sh.get("color")):
        css["boxShadow"] = f"{sh.get('x', 0)}px {sh.get('y', 0)}px {sh.get('br', 0)}px {sh.get('nm', 0)}px {_rgba(sh['color'])}"
    if _rgba(skin.get("font_color")):
        css["color"] = _rgba(skin["font_color"])
    px = font_px(skin)
    if px:
        css["fontSize"] = f"{px}px"
    if skin.get("font_weight"):
        css["fontWeight"] = "700" if str(skin["font_weight"]) == "bold" else str(skin["font_weight"]).replace("normal", "400")
    if skin.get("font_style") == "italic":
        css["fontStyle"] = "italic"
    width = skin.get("border_width") or 0
    if width and _rgba(skin.get("border_color")):
        css["border"] = f"{width}px solid {_rgba(skin['border_color'])}"
    else:
        css["border"] = "0"
    if skin.get("border_style") == "rc":
        css["borderRadius"] = "8px"
    elif skin.get("border_style") == "custom" and skin.get("border_radius"):
        css["borderRadius"] = f"{skin['border_radius']}px"
    return css


class Skins:
    def __init__(self, catalogue, project, templates):
        self.cat = catalogue
        self.css, self.font = {}, {}
        for f in sorted(project.glob("themes/*/*.json")):
            try:
                s = read_json(f)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if s.get("kuid"):
                self.css[s["kuid"]] = to_css(s)
                self.font[s["kuid"]] = (font_px(s) or 0, str(s.get("font_weight")) == "bold", _dark(s.get("font_color")))
        # Default skin per widget type, as the generator will write it.
        self.defaults = {t: tmpl.get("_skin_") for t, tmpl in templates.items() if tmpl.get("_skin_") in self.css}
        self.pads = {t: tmpl.get("_padding_") for t, tmpl in templates.items() if tmpl.get("_padding_")}
        self.roles = self._roles(project)

    def _roles(self, project):
        use = collections.defaultdict(collections.Counter)
        for sm in project.glob("forms/*/*.sm"):
            for w in read_sm(sm).values():
                k = w.get("_skin_")
                if k in self.css:
                    use[w["wType"]][k] += 1
        labels = use["Label"]
        name = self.cat.skin_name

        def best(pred):
            # text roles must read on a light form: dark text only
            cands = [(n, k) for k, n in labels.items() if self.font[k][2] and pred(*self.font[k][:2])]
            return name(max(cands)[1]) if cands else None

        return {k: v for k, v in {
            "heading": best(lambda px, bold: bold and px >= 28),
            "subheading": best(lambda px, bold: bold and 14 <= px < 24),
            "body": best(lambda px, bold: not bold and 14 <= px <= 20),
            "button": name(use["Button"].most_common(1)[0][0]) if use["Button"] else None,
            "input": name(use["TextField"].most_common(1)[0][0]) if use["TextField"] else None,
        }.items() if v}

    def payload(self):
        """For the browser: css by kuid and by name, default skin per widget type, style roles."""
        by_name = {self.cat.skin_name(k): css for k, css in self.css.items()}
        return {"by_kuid": self.css, "by_name": by_name, "defaults": self.defaults, "pads": self.pads, "roles": self.roles}
