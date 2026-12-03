"""The Spec attribute table: short Spec names <-> .sm JSON properties."""

LAYOUTS = {2: "free", 3: "horizontal", 4: "vertical"}   # verified in Visualizer's konyCop rules
LAYOUT_CODES = {v: k for k, v in LAYOUTS.items()}
DIM_REFS = {"preferred"}


# --- codecs: encode(json value, ctx) -> spec value; decode(spec value, ctx) -> json value ---

def dim_enc(v, ctx):
    if isinstance(v, str):
        return "raw:" + v  # legacy plain-string dimension, kept as written
    if isinstance(v, dict) and set(v) == {"type", "value"}:
        t, val = v["type"], v["value"]
        if t == "string" and isinstance(val, str) and val not in DIM_REFS and val != "unset":
            return val  # "" (cleared) is written as ""
        if t == "ref" and val in DIM_REFS:
            return val
        if t == "number" and val == "":
            return "unset"
    return v


def dim_dec(v, ctx):
    if isinstance(v, str) and v.startswith("raw:"):
        return v[4:]
    if isinstance(v, str):
        if v in DIM_REFS:
            return {"type": "ref", "value": v}
        if v == "unset":
            return {"type": "number", "value": ""}
        return {"type": "string", "value": v}
    return v


def plain_enc(v, ctx):
    return v


plain_dec = plain_enc


def skin_enc(v, ctx):
    return ctx.cat.skin_name(v) if isinstance(v, str) else v


def skin_dec(v, ctx):
    return ctx.cat.skin_kuid(v) if isinstance(v, str) else v


def layout_enc(v, ctx):
    return LAYOUTS.get(v, v)


def layout_dec(v, ctx):
    return LAYOUT_CODES.get(v, v)


def comp_enc(v, ctx):
    return ctx.cat.comp_by_kuid.get(v, v)


def comp_dec(v, ctx):
    comp = ctx.cat.components.get(v)
    return comp["kuid"] if comp else v


def tmpl_enc(v, ctx):
    return ctx.cat.tmpl_by_kuid.get(v, v) if isinstance(v, str) else v


def tmpl_dec(v, ctx):
    if isinstance(v, str) and v in ctx.cat.templates:
        return ctx.cat.templates[v]["kuid"]
    return v


DIM = (dim_enc, dim_dec)
PLAIN = (plain_enc, plain_dec)
SKIN = (skin_enc, skin_dec)
LAYOUT = (layout_enc, layout_dec)
COMP = (comp_enc, comp_dec)
TMPL = (tmpl_enc, tmpl_dec)

# (spec name, json key, codec). Order here is the order attributes are written.
ATTRS = [
    ("ref", "sourceUserWidget", COMP),
    ("master", "masterType", PLAIN),
    ("data", "data", PLAIN),
    ("layout", "layouttype", LAYOUT),
    ("w", "_width_", DIM),
    ("h", "_height_", DIM),
    ("top", "_top_", DIM),
    ("left", "_left_", DIM),
    ("right", "_right_", DIM),
    ("bottom", "_bottom_", DIM),
    ("cx", "centerx", DIM),
    ("cy", "centery", DIM),
    ("minw", "minwidth", DIM),
    ("minh", "minheight", DIM),
    ("maxw", "maxwidth", DIM),
    ("maxh", "maxheight", DIM),
    ("text", "_text_", PLAIN),
    ("i18n", "texti18n", PLAIN),
    ("xi18n", "_i18n_text_", PLAIN),
    ("placeholder", "_placeholder_", PLAIN),
    ("pi18n", "placeholderi18n", PLAIN),
    ("tip", "tooltip", PLAIN),
    ("src", "_src_", PLAIN),
    ("skin", "_skin_", SKIN),
    ("fskin", "focusskin", SKIN),
    ("hskin", "hoverskin", SKIN),
    ("pskin", "placeholderskin", SKIN),
    ("rowskin", "rowskin", SKIN),
    ("rowfskin", "rowfocusskin", SKIN),
    ("hdrskin", "sectionheaderskin", SKIN),
    ("titleskin", "titleBarSkin", SKIN),
    ("dropimg", "dropdownimage", PLAIN),
    ("selected", "selectedkey", PLAIN),
    ("visible", "isvisible", PLAIN),
    ("align", "contentalignment", PLAIN),
    ("wrap", "_wrapping_", PLAIN),
    ("autogrow", "autogrowmode", PLAIN),
    ("clip", "clipbounds", PLAIN),
    ("z", "zindex", PLAIN),
    ("margin", "_margin_", PLAIN),
    ("pad", "_padding_", PLAIN),
    ("padpx", "paddinginpixel", PLAIN),
    ("web", "desktopweb", PLAIN),
    ("secure", "securetextentry", PLAIN),
    ("kbd", "keyboardtype", PLAIN),
    ("maxlen", "maxtextlength", PLAIN),
    ("scale", "imagescalemode", PLAIN),
    ("items", "masterdata", PLAIN),
    ("date", "datecomponents", PLAIN),     # calendar: [day, month, year, 0, 0, 0]
    ("template", "rowtemplate", PLAIN),
    ("header", "sectionheadertemplate", PLAIN),
    ("datamap", "widgetdatamap", PLAIN),
    ("sep", "separatorrequired", PLAIN),
    ("sepcolor", "separatorcolor", PLAIN),
    ("septhick", "separatorthickness", PLAIN),
    ("title", "_title_", PLAIN),
    ("a11y", "accessibilityconfig", PLAIN),
    ("dskins", "disabledSkins", PLAIN),
    ("loadimg", "imagewhiledownloading", PLAIN),
    ("scroll", "enablescrolling", PLAIN),
    ("breakpoints", "breakpointInfo", PLAIN),
    ("respcfg", "responsiveconfig", PLAIN),
    ("viz", "vizProps", PLAIN),      # form: {"globalRespDesignEnabled": true} = responsive design on
    ("vizp", "vizprops", PLAIN),
]
BY_SPEC = {a[0]: a for a in ATTRS}
BY_JSON = {a[1]: a for a in ATTRS}

# responsiveData props, written as b<N>.<name>
RESP = {
    "width": ("w", DIM), "height": ("h", DIM), "top": ("top", DIM), "left": ("left", DIM),
    "right": ("right", DIM), "bottom": ("bottom", DIM), "centerX": ("cx", DIM),
    "centerY": ("cy", DIM), "minWidth": ("minw", DIM), "minHeight": ("minh", DIM),
    "maxWidth": ("maxw", DIM), "maxHeight": ("maxh", DIM), "skin": ("skin", SKIN),
    "isVisible": ("visible", PLAIN), "text": ("text", PLAIN), "layoutType": ("layout", LAYOUT),
    "rowTemplate": ("template", TMPL), "contentAlignment": ("align", PLAIN),
    "padding": ("pad", PLAIN), "margin": ("margin", PLAIN), "zIndex": ("z", PLAIN),
}
RESP_BY_SPEC = {v[0]: (k, v[1]) for k, v in RESP.items()}

# Properties the generator always sets itself.
STRUCTURAL = {"id", "kuid", "parent", "children", "pf", "wType"}
# Properties derived from other attributes (see generate.py).
DERIVED = {"responsiveData", "dataDiffs", "rowTemplateId", "sectionHeaderTemplateId"}
