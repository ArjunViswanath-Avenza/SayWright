"""Read access to knowledge/visualizer_catalog.json (built by tools/build_knowledge.py)."""
import functools
import json
import pathlib

CATALOG = pathlib.Path(__file__).resolve().parents[1] / "knowledge" / "visualizer_catalog.json"


@functools.lru_cache(maxsize=1)
def catalog():
    return json.loads(CATALOG.read_text(encoding="utf-8")) if CATALOG.exists() else {}


def allowed_attrs(spec_type):
    """Spec attributes Visualizer supports on this widget type, or None when the catalog is missing."""
    attrs = catalog().get("spec_attrs", {}).get(spec_type)
    return set(attrs) if attrs is not None else None
