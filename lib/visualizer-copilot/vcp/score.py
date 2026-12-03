"""Score a generated Form Spec tree against the real form's tree.

Widget ids differ between a generated form and the real one, so structure is
compared through id-free multisets:
  types         one entry per widget: its type
  type_parent   (type, parent's type)   the plan's "(widget type, parent)" pairs
  type_depth    (type, nesting depth)
  paths         type path from the root, e.g. form/flex/flex/label (strictest structure measure)
  texts         visible text and placeholders, lowercased and trimmed (recall)
  components    component refs
"""
from collections import Counter


def _f1(gold, pred):
    if not gold and not pred:
        return 1.0
    tp = sum((gold & pred).values())
    p = tp / max(sum(pred.values()), 1)
    r = tp / max(sum(gold.values()), 1)
    return round(2 * p * r / (p + r), 3) if p + r else 0.0


def _features(root):
    types, tp, td, texts, comps, paths = Counter(), Counter(), Counter(), Counter(), Counter(), Counter()

    def visit(n, parent_type, depth, path=""):
        path = f"{path}/{n.type}" if path else n.type
        paths[path] += 1
        types[n.type] += 1
        tp[(n.type, parent_type)] += 1
        td[(n.type, depth)] += 1
        for k in ("text", "placeholder"):
            v = n.attrs.get(k)
            if isinstance(v, str) and v.strip():
                texts[" ".join(v.lower().split())] += 1
        if n.type == "component":
            comps[n.attrs.get("ref")] += 1
        for c in n.children:
            visit(c, n.type, depth + 1, path)

    visit(root, None, 0)
    return {"types": types, "type_parent": tp, "type_depth": td, "paths": paths, "texts": texts, "components": comps}


def score(gold_root, pred_root):
    g, p = _features(gold_root), _features(pred_root)
    tg = g["texts"]
    out = {k: _f1(g[k], p[k]) for k in ("types", "type_parent", "type_depth", "paths", "components")}
    out["text_recall"] = round(sum((tg & p["texts"]).values()) / max(sum(tg.values()), 1), 3)
    out["widgets_gold"] = sum(g["types"].values())
    out["widgets_pred"] = sum(p["types"].values())
    return out
