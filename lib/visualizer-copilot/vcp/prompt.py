"""Build the model prompt: grammar, project vocabulary, retrieved examples, the brief."""
import collections
import re

from .sm_io import read_sm

GRAMMAR = """\
You write Form Specs for Temenos Quantum Visualizer forms. Output ONLY the Spec, no prose.

Form Spec rules:
- One widget per line: <type> <id> then key=value pairs. Two spaces of indentation per nesting level.
- The first line is: form <formId>
- Types: flex (container), scrollflex (scrolling container), label, richtext, button, image,
  textbox (single-line input), textarea, listbox (dropdown), calendar, segment (repeating list),
  component (a reusable component from the list below).
- Only form, flex and scrollflex may contain other widgets.
- Ids are unique, letters/digits only, with prefixes: flx, lbl, btn, tbx, img, seg, lst, cal, txa, rtx.
- Values: plain token (no spaces) or "quoted text". Sizes: 10dp, 50%, preferred.
- Common keys: layout=free|vertical|horizontal (on flex), w, h, top, left, right, bottom, cx, cy (centre x/y),
  text, placeholder, src (image file), skin (ONLY names from the skin list), secure=true (password box),
  visible=false, ref=<component name> (on component), template=<row template top flex> (on segment).
- In layout=free children are placed with top/left (or cx/cy); in vertical/horizontal they stack in order.
- Do not write breakpoint overrides (b1., b2., b3.), event bindings (ev.) or x. keys.
"""


def strip_for_example(spec_text):
    """Drop breakpoint overrides, events and raw keys from an example Spec to save tokens."""
    out = []
    for line in spec_text.splitlines():
        out.append(re.sub(r'\s(b\d+(\.\S+)?|ev\.\S+|x\.\S+|resp)=(\{[^}]*\}|"(?:[^"\\]|\\.)*"|\S+)', "", line))
    return "\n".join(out)


def skin_palette(cat, forms_dir, limit_per_type=12):
    """Skins actually used by the project's forms, per widget type, most used first."""
    use = collections.defaultdict(collections.Counter)
    for sm in forms_dir.glob("*.sm"):
        for w in read_sm(sm).values():
            k = w.get("_skin_")
            if isinstance(k, str) and k in cat.skins:
                use[w["wType"]][cat.skins[k]["name"]] += 1
    lines = []
    for wtype in sorted(use):
        names = [n for n, _ in use[wtype].most_common(limit_per_type)]
        lines.append(f"{wtype}: " + ", ".join(names))
    return "\n".join(lines)


def component_list(cat):
    lines = []
    for name, c in sorted(cat.components.items()):
        inner = [w["id"] for w in c["widgets"] if w["wType"] in ("Label", "Button", "Image")][:8]
        lines.append(f"{name} (contains {', '.join(inner)})")
    return "\n".join(lines)


def build_messages(brief, form_id, examples, palette, components):
    ex = "\n\n".join(f"Example: {name}\n{strip_for_example(text)}" for name, text in examples)
    user = (f"Skins by widget type (use only these names):\n{palette}\n\n"
            f"Components:\n{components}\n\n"
            f"Similar forms from this project:\n{ex}\n\n"
            f"Write the Form Spec for form {form_id}:\n{brief.strip()}\n")
    return [{"role": "system", "content": GRAMMAR}, {"role": "user", "content": user}]


def extract_spec(reply):
    """Take the Spec out of a model reply (drop code fences, thinking and prose around it)."""
    reply = re.sub(r"<think>.*?</think>", "", reply, flags=re.S)
    m = re.search(r"```[a-z]*\n(.*?)```", reply, flags=re.S)
    body = m.group(1) if m else reply
    lines = body.splitlines()
    start = next((i for i, l in enumerate(lines) if l.strip().startswith("form ")), 0)
    return "\n".join(l for l in lines[start:] if l.strip()) + "\n"
