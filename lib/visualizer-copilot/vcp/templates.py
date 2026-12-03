"""Per-widget-type default JSON, learned from real forms.

The generator starts every widget from its type's template and then applies
the Spec attributes, so properties the Spec does not carry get the value most
real widgets of that type have.
"""
import collections
import json
import pathlib

from .attrs import STRUCTURAL
from .sm_io import read_json


def template_key(wtype, master_type=None):
    """Component instances come in two kinds with different property sets:
    masterType 0 (MASTER_TYPE_DEFAULT, overrides in dataDiffs) and
    masterType 1 (MASTER_TYPE_USERWIDGET, values in data). Each gets its own template."""
    if wtype == "UserWidgetInstance" and master_type == 1:
        return "UserWidgetInstance#userwidget"
    return wtype


def _is_dim(v):
    return isinstance(v, dict) and set(v) == {"type", "value"}


def _widgets(roots):
    for root in roots:
        for f in pathlib.Path(root).rglob("*.sm/*.json"):
            try:
                w = read_json(f)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if "wType" in w and "id" in w:
                yield w


def learn(roots, exclude_forms=()):
    """Return {wType: template dict} from every form widget under roots."""
    counts = collections.Counter()
    values = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    for w in _widgets(roots):
        if w.get("pf") in exclude_forms or w.get("id") in exclude_forms:
            continue
        t = template_key(w["wType"], w.get("masterType"))
        counts[t] += 1
        for k, v in w.items():
            if k not in STRUCTURAL:
                values[t][k][json.dumps(v, sort_keys=True)] += 1
    templates = {}
    for t, n in counts.items():
        tmpl = {}
        for k, vc in values[t].items():
            present = sum(vc.values())
            if present * 2 < n:
                continue
            raw, top = vc.most_common(1)[0]
            v = json.loads(raw)
            if isinstance(v, (dict, list)) and not _is_dim(v) and top * 2 < present:
                v = type(v)()
            tmpl[k] = v
        templates[t] = tmpl
    return templates, dict(counts)


def build(project_roots, fallback_roots=(), exclude_forms=()):
    """Project templates first; types the project lacks come from the fallback corpus."""
    templates, counts = learn(project_roots, exclude_forms)
    if fallback_roots:
        extra, extra_counts = learn(fallback_roots)
        for t, tmpl in extra.items():
            if t not in templates:
                templates[t] = tmpl
                counts[t] = f"fallback:{extra_counts[t]}"
    return templates, counts
