"""Extractor: a Visualizer .sm form folder -> Form Spec.

mode="compact" writes only Spec attributes (what a model would write).
mode="full" also writes x.<property> for everything else that differs from the
type template, so the generator can rebuild the form exactly; it exists to test
the generator, not for prompts.
"""
import collections
import re

from .attrs import ATTRS, DERIVED, RESP, STRUCTURAL, PLAIN
from .spec import DELETE, Node, spec_type
from .templates import template_key
from .sm_io import read_sm

MISSING = object()
BP_NAME = re.compile(r"b\d+")
EVENT_KEY = re.compile(r"ide_|ontouch")
INFO_KEYS = {"kuid", "srcKUID", "wType", "isRoot"}
# Content a reader needs to see even when it equals the type default.
ALWAYS = {"sourceUserWidget", "rowtemplate", "_text_", "texti18n", "_src_", "_placeholder_"}


class Ctx:
    def __init__(self, catalogue, templates, channel="desktop", mode="compact"):
        self.cat = catalogue
        self.templates = templates
        self.channel = channel
        self.mode = mode
        self.lost = collections.Counter()      # compact mode: properties dropped
        self.warnings = []


def _dd_matches(dd, comp):
    if not isinstance(dd, dict) or set(dd) != {w["id"] for w in comp["widgets"]}:
        return False
    by_id = {w["id"]: w for w in comp["widgets"]}
    for inner, entry in dd.items():
        info = entry.get("__info__", {})
        src = by_id[inner]
        if set(info) - INFO_KEYS or info.get("srcKUID") != src["kuid"] or info.get("wType") != src["wType"]:
            return False
        if bool(info.get("isRoot")) != src["isRoot"]:
            return False
    return True


def encode_widget(w, ctx, form_id):
    t = w["wType"]
    tmpl = ctx.templates.get(template_key(t, w.get("masterType")), ctx.templates.get(t, {}))
    attrs = {}
    handled = set(STRUCTURAL) | DERIVED | ({"controllerInfo"} if t == "Form" else set())

    for short, key, (enc, _dec) in ATTRS:
        handled.add(key)
        if key in w:
            shown = key in ALWAYS and w[key] not in ("", None)
            if shown or key not in tmpl or w[key] != tmpl[key]:
                attrs[short] = enc(w[key], ctx)
        elif key in tmpl:
            attrs[short] = DELETE

    rd, trd = w.get("responsiveData", MISSING), tmpl.get("responsiveData", MISSING)
    if isinstance(rd, dict) and any(not BP_NAME.fullmatch(bp) for bp in rd):
        ctx.warnings.append(f"{form_id}/{w['id']}: responsiveData has odd breakpoint names {sorted(rd)}; kept raw")
        attrs["x.responsiveData"] = rd
    elif rd != trd:
        if rd is MISSING:
            attrs["resp"] = DELETE
        elif not rd:
            attrs["resp"] = {}
        else:
            for bp, props in rd.items():
                if not props:
                    attrs[bp] = {}
                if props.get("rowTemplate") and props["rowTemplate"] not in ctx.cat.tmpl_by_kuid:
                    ctx.warnings.append(f"{form_id}/{w['id']}: {bp}.rowTemplate {props['rowTemplate']} matches no template; "
                                        "the live preview build fails ('appName')")
                for p, v in props.items():
                    name, (enc, _dec) = RESP.get(p, (p, PLAIN))
                    attrs[f"{bp}.{name}"] = enc(v, ctx)

    if t == "UserWidgetInstance":
        comp = ctx.cat.components.get(ctx.cat.comp_by_kuid.get(w.get("sourceUserWidget"), ""))
        dd = w.get("dataDiffs")
        master = w.get("masterType", 0)
        if comp is None:
            ctx.warnings.append(f"{form_id}/{w['id']}: component {w.get('sourceUserWidget')} not in userwidgets/; "
                                "the form fails to render ('kitem is not a function')")
        # The generator takes masterType from the component; say it when it cannot.
        if "masterType" in w and (comp is None or comp["masterType"] != master):
            attrs["master"] = master
        if master == 1:
            if dd is not None:
                ctx.warnings.append(f"{form_id}/{w['id']}: masterType 1 instance has dataDiffs; kept raw")
                attrs["x.dataDiffs"] = dd
        elif comp and _dd_matches(dd, comp):
            for inner, entry in dd.items():
                for p, v in entry.items():
                    if p == "__info__" or (p == "__events__" and v == {}):
                        continue
                    attrs[f"set.{inner}.{p}"] = v
        elif dd is not None:
            ctx.warnings.append(f"{form_id}/{w['id']}: dataDiffs do not match component; kept raw")
            attrs["x.dataDiffs"] = dd
        elif ctx.mode == "full":
            # Some instances carry no dataDiffs at all; the generator would add them.
            attrs["x.dataDiffs"] = DELETE

    if t == "Segment":
        for name_key, id_key in (("rowtemplate", "rowTemplateId"), ("sectionheadertemplate", "sectionHeaderTemplateId")):
            root_id = w.get(name_key)
            expected = ctx.cat.template_kuid_for_root(ctx.channel, root_id) if root_id else None
            if id_key not in w:
                attrs[f"x.{id_key}"] = DELETE
            elif w[id_key] != expected:
                ctx.warnings.append(f"{form_id}/{w['id']}: {id_key} does not match template '{root_id}'; kept raw")
                attrs[f"x.{id_key}"] = w[id_key]

    if t == "Form":
        expected = {"default": {"channel": ctx.channel, "fileType": "js", "name": w["id"] + "Controller"}}
        if w.get("controllerInfo") != expected:
            attrs["x.controllerInfo"] = w.get("controllerInfo")

    # Event bindings to action sequences in <form>ControllerActions.js (ide_onClick="AS_Button_...").
    for k in sorted(set(w) | set(tmpl)):
        if k in handled or not EVENT_KEY.match(k):
            continue
        handled.add(k)
        if k not in w:
            attrs["ev." + k] = DELETE
        elif k not in tmpl or w[k] != tmpl[k]:
            attrs["ev." + k] = w[k]

    for k, v in w.items():
        if k in handled or (k in tmpl and tmpl[k] == v):
            continue
        if ctx.mode == "full":
            attrs["x." + k] = v
        else:
            ctx.lost[k] += 1
    for k in tmpl:
        if k not in w and k not in handled:
            if ctx.mode == "full":
                attrs["x." + k] = DELETE
            else:
                ctx.lost[k] += 1
    return attrs


def extract_form(folder, ctx):
    widgets = read_sm(folder)
    roots = [w for w in widgets.values() if w["wType"] == "Form"] or \
            [w for w in widgets.values() if not w.get("parent")]
    if len(roots) != 1:
        raise ValueError(f"{folder}: expected one root widget, found {len(roots)}")
    root = roots[0]
    seen = set()

    def build(w):
        seen.add(w["id"])
        node = Node(type=spec_type(w["wType"]), id=w["id"], attrs=encode_widget(w, ctx, root["id"]))
        for cid in w.get("children") or []:
            if cid in widgets:
                node.children.append(build(widgets[cid]))
            else:
                ctx.warnings.append(f"{root['id']}: child '{cid}' of '{w['id']}' has no file")
        return node

    tree = build(root)
    orphans = sorted(set(widgets) - seen)
    for o in orphans:
        ctx.warnings.append(f"{root['id']}: orphan widget file '{o}' not in the tree; skipped")
    return tree, widgets, orphans
