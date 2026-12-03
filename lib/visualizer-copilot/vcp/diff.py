"""Compare an original widget with a regenerated one, ignoring regenerated kuids."""
import json


def normalise(w):
    w = json.loads(json.dumps(w))
    w.pop("kuid", None)
    for entry in (w.get("dataDiffs") or {}).values():
        if isinstance(entry, dict):
            entry.get("__info__", {}).pop("kuid", None)
    return w


def diff_widget(a, b):
    """Sorted list of property names whose values differ."""
    a, b = normalise(a), normalise(b)
    return sorted(k for k in set(a) | set(b) if a.get(k, "<absent>") != b.get(k, "<absent>"))


EMPTY = (None, False, "", {}, [])


def material_diff(a, b):
    """Like diff_widget, but a property that is absent on one side and empty
    (None/false/""/{}/[]) on the other does not count."""
    a, b = normalise(a), normalise(b)
    out = []
    for k in set(a) | set(b):
        va, vb = a.get(k, "<absent>"), b.get(k, "<absent>")
        if va == vb:
            continue
        if (va == "<absent>" and vb in EMPTY) or (vb == "<absent>" and va in EMPTY):
            continue
        out.append(k)
    return sorted(out)
