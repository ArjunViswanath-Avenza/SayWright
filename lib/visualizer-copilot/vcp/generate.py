"""Generator: Form Spec -> Visualizer .sm widget dicts (and files)."""
import copy
import pathlib
import re

from .attrs import BY_SPEC, RESP_BY_SPEC, PLAIN
from .spec import DELETE, SpecError
from .templates import template_key
from .sm_io import new_kuid, write_json

CONTAINERS = {"Form", "FlexContainer", "FlexScrollContainer"}
_BP = re.compile(r"(b\d+)(?:\.(.+))?$")
_KUID = re.compile(r"[a-z][0-9a-f]{31}$")


def build_widget(node, parent_id, form_id, ctx, errors):
    t = node.wtype
    master = None
    if t == "UserWidgetInstance":
        comp = ctx.cat.components.get(node.attrs.get("ref"))
        master = node.attrs.get("master", comp["masterType"] if comp else None)
    key = template_key(t, master)
    if key not in ctx.templates:
        key = t
    if key not in ctx.templates:
        errors.append(f"line {node.line}: no template for widget type {t}")
        return None
    w = copy.deepcopy(ctx.templates[key])
    if master is not None:
        w["masterType"] = master
    w["id"], w["kuid"], w["wType"] = node.id, new_kuid(), t
    if t != "Form":
        w["parent"], w["pf"] = parent_id, form_id
    if node.children and t not in CONTAINERS:
        errors.append(f"line {node.line}: {node.type} '{node.id}' cannot have children")
    if t in CONTAINERS:
        w["children"] = [c.id for c in node.children]

    resp, overrides, raw = None, {}, {}
    for key, val in node.attrs.items():
        if key in BY_SPEC:
            _short, jkey, (_enc, dec) = BY_SPEC[key]
            if val is DELETE:
                w.pop(jkey, None)
            else:
                w[jkey] = dec(val, ctx)
        elif key == "resp":
            resp = DELETE if val is DELETE else {}
        elif _BP.match(key):
            bp, prop = _BP.match(key).groups()
            if resp is None or resp is DELETE:
                resp = {}
            props = resp.setdefault(bp, {})
            if prop is not None:
                jprop, (_enc, dec) = RESP_BY_SPEC.get(prop, (prop, PLAIN))
                props[jprop] = dec(val, ctx)
        elif key.startswith("set."):
            inner, _, prop = key[4:].partition(".")
            if not prop:
                errors.append(f"line {node.line}: '{key}' must be set.<widget>.<property>")
                continue
            overrides.setdefault(inner, {})[prop] = val
        elif key.startswith("x.") or key.startswith("ev."):
            raw[key.partition(".")[2]] = val
        else:
            errors.append(f"line {node.line}: unknown attribute '{key}' on {node.type} '{node.id}'")

    # right without left, bottom without top (13 real AvenzaBank widgets): the template's default left/top would win
    if "right" in node.attrs and "left" not in node.attrs:
        w.pop("_left_", None)
    if "bottom" in node.attrs and "top" not in node.attrs:
        w.pop("_top_", None)

    if resp is DELETE:
        w.pop("responsiveData", None)
    elif resp is not None:
        w["responsiveData"] = resp

    if t == "UserWidgetInstance" and w.get("masterType") == 1:
        # MASTER_TYPE_USERWIDGET instances keep their values in `data`, never dataDiffs.
        if "dataDiffs" not in raw:
            w.pop("dataDiffs", None)
        w.setdefault("data", {})
        if overrides:
            errors.append(f"line {node.line}: set.* applies to masterType 0 components; use data= here")
    elif t == "UserWidgetInstance" and "dataDiffs" not in raw:
        name = ctx.cat.comp_by_kuid.get(w.get("sourceUserWidget"))
        if name is None:
            # The project itself may reference a component whose model is missing;
            # keep the reference as written and let the validator flag it.
            ctx.warnings.append(f"line {node.line}: component '{node.attrs.get('ref')}' not found in userwidgets/")
            if overrides:
                errors.append(f"line {node.line}: set.* needs a component that exists")
        else:
            dd = {}
            for inner in ctx.cat.components[name]["widgets"]:
                info = {"kuid": new_kuid(), "srcKUID": inner["kuid"], "wType": inner["wType"]}
                if inner["isRoot"]:
                    info["isRoot"] = True
                dd[inner["id"]] = {"__events__": {}, "__info__": info}
            for inner, props in overrides.items():
                if inner not in dd:
                    errors.append(f"line {node.line}: component {name} has no widget '{inner}'")
                    continue
                dd[inner].update(props)
            w["dataDiffs"] = dd
    elif overrides:
        errors.append(f"line {node.line}: set.* is only valid on a component")

    if t == "Segment":
        for name_key, id_key in (("rowtemplate", "rowTemplateId"), ("sectionheadertemplate", "sectionHeaderTemplateId")):
            if id_key in raw:
                continue
            root_id = w.get(name_key)
            kuid = ctx.cat.template_kuid_for_root(ctx.channel, root_id) if root_id else None
            if root_id and kuid is None:
                errors.append(f"line {node.line}: segment template '{root_id}' not found in templates/{ctx.channel}/segments")
            w[id_key] = kuid

    # a calendar's date is held four ways; the template's own (AvenzaBank: 13/10/2026) must not show through
    if t == "Calendar" and isinstance(w.get("datecomponents"), list) and len(w["datecomponents"]) >= 3:
        d, m, y = (int(v) for v in w["datecomponents"][:3])
        w["datecomponents"] = [d, m, y, 0, 0, 0]
        w["entereddate"] = [d, m, y, 0, 0, 0]
        fmt = w.get("dateformat") or "dd/MM/yyyy"
        text = fmt.replace("dd", f"{d:02d}").replace("MM", f"{m:02d}").replace("yyyy", str(y))
        w["_date_"] = w["formatteddate"] = text

    if t == "Form" and "controllerInfo" not in raw:
        w["controllerInfo"] = {"default": {"channel": ctx.channel, "fileType": "js", "name": node.id + "Controller"}}

    for k, v in raw.items():
        if v is DELETE:
            w.pop(k, None)
        else:
            w[k] = v

    for k in ("_skin_", "focusskin", "hoverskin", "placeholderskin"):
        v = w.get(k)
        if isinstance(v, str) and v and not _KUID.match(v) and v not in ctx.cat.skin_by_name:
            ctx.warnings.append(f"line {node.line}: {node.id}.{k} '{v}' is neither a known skin name nor a kuid")
    return w


def generate_form(root, ctx):
    """Return {widget id: widget dict}; raises SpecError listing every problem."""
    errors, out = [], {}
    if root.wtype != "Form":
        errors.append(f"line {root.line}: the top-level widget must be 'form'")

    def visit(node, parent_id):
        if node.id in out:
            errors.append(f"line {node.line}: duplicate widget id '{node.id}'")
            return
        w = build_widget(node, parent_id, root.id, ctx, errors)
        if w is not None:
            out[node.id] = w
        for c in node.children:
            visit(c, node.id)

    visit(root, None)
    if errors:
        raise SpecError("\n".join(errors))
    return out


def write_form(widgets, forms_dir, form_id):
    folder = pathlib.Path(forms_dir) / f"{form_id}.sm"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.json"):
        old.unlink()
    for wid, w in widgets.items():
        write_json(folder / f"{wid}.json", w)
    return folder
