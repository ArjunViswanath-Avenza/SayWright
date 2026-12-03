"""Write the designed form into a Visualizer project as a .sm folder plus controller stubs."""
import copy
import pathlib
import re

from vcp import templates as tmpl_mod
from vcp.extract import Ctx
from vcp.generate import generate_form, write_form
from vcp.spec import format_spec

CONTROLLER = "define({ \n\n //Type your controller code here \n\n });"
ACTIONS = ("define({ \n\n /* \n This is an auto generated file and any modifications to it may result in "
           "corruption of the action sequence.\n */\n\n});")


FLOW = ("vertical", "horizontal")
TEMPLATE_CENTRES = {"flex": ("cx",), "scrollflex": ("cx",), "image": ("cx", "cy")}
VERTICAL_GAP = "10dp"


def normalise(root):
    """Make spacing explicit so Visualizer matches the preview.

    In a flow (vertical/horizontal) flex Visualizer uses a child's top/left as the space before it, so a
    value inherited from the project's templates (AvenzaBank text boxes: top=35dp) would open gaps.
    Flexes with a preferred height grow with their content in Visualizer only with autogrowmode=1."""
    root = copy.deepcopy(root)

    def visit(n):
        layout = n.attrs.get("layout")
        if n.type not in ("form", "flex", "scrollflex", "component"):
            n.attrs.pop("layout", None)       # left over from before the validator caught it
        # AvenzaBank's flex / scroll flex / image templates carry centerX=50% (images also centerY=50%). Kony lets a
        # centre win over left/top, in flows too (determineHorizontalFlowX: x = previous right + centerX - width/2),
        # so an inherited centre moved a 35% panel to the middle of the form. Only a centre that was asked for stays.
        for attr in TEMPLATE_CENTRES.get(n.type, ()):
            n.attrs.setdefault(attr, "unset")
        # preferred on any breakpoint (b2.h / b3.h too): autogrow is not a breakpoint property, so it is on for all of
        # them; a dp height on the others still fixes those. Without it Visualizer keeps a stacked row at its desktop
        # height and the stacked parts run over the next section (frmWelcome on tablet, 2026-11-10).
        # a button's focus/hover skins come from the project template otherwise: AvenzaBank's is defBtnFocus (blue
        # box, white 24px text), so a link or button turned into a blue box when clicked in Visualizer (2026-12-01)
        if n.type == "button" and n.attrs.get("skin"):
            n.attrs.setdefault("fskin", n.attrs["skin"])
            n.attrs.setdefault("hskin", n.attrs["skin"])
        # a value drawn in the design (Figma: "Female", "14 Mar 1994") came as the placeholder: a dropdown shows it only
        # as a chosen item, a calendar only as its date (else the template's 13/10/2026 or today shows)
        hint = n.attrs.get("placeholder")
        asks = isinstance(hint, str) and re.match(r"(?i)\s*(please\s+)?(select|choose|pick)\b", hint)
        if n.type == "listbox" and not n.attrs.get("items") and isinstance(hint, str) and hint.strip() and not asks:
            n.attrs["items"] = [["lb1", hint.strip()]]
            n.attrs.setdefault("selected", "lb1")
        if n.type == "calendar" and "date" not in n.attrs and isinstance(hint, str):
            day = _date(hint)
            if day:
                n.attrs["date"] = day
        if n.type in ("flex", "scrollflex") and any(v == "preferred" for k, v in n.attrs.items() if k == "h" or k.endswith(".h")):
            n.attrs.setdefault("autogrow", 1)
        for i, c in enumerate(n.children):
            if layout in FLOW:
                c.attrs.setdefault("top", VERTICAL_GAP if layout == "vertical" and i > 0 else "0dp")
                c.attrs.setdefault("left", "0dp")
            visit(c)

    visit(root)
    return root


MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}


def _date(text):
    """"14 Mar 1994" | "14/03/1994" | "March 14, 1994" -> [14, 3, 1994, 0, 0, 0], or None."""
    t = text.strip().lower()
    m = re.fullmatch(r"(\d{1,2})[\s/.-]+([a-z]{3,9}|\d{1,2})[\s/.,-]+(\d{4})", t)
    if m:
        d, mo, y = int(m.group(1)), MONTHS.get(m.group(2)[:3]) if not m.group(2).isdigit() else int(m.group(2)), int(m.group(3))
    else:
        m = re.fullmatch(r"([a-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})", t)
        if not m:
            return None
        d, mo, y = int(m.group(2)), MONTHS.get(m.group(1)[:3]), int(m.group(3))
    if not mo or not 1 <= mo <= 12 or not 1 <= d <= 31:
        return None
    return [d, mo, y, 0, 0, 0]


def export(root, catalogue, project, channel="desktop", spec_dir=None, template_roots=None):
    """template_roots: where widget defaults are learned from (default: the project's own forms). A new project has
    few forms, so Saywright adds the forms of the project it was created from."""
    project = pathlib.Path(project)
    templates, _ = tmpl_mod.build(template_roots or [project / "forms"])
    ctx = Ctx(catalogue, templates, channel)
    root = normalise(root)
    widgets = generate_form(root, ctx)
    folder = write_form(widgets, project / "forms" / channel, root.id)
    ctl = project / "controllers" / channel / f"{root.id}Controller"
    created = []
    if not ctl.exists():
        ctl.mkdir(parents=True)
        (ctl / f"{root.id}Controller.js").write_text(CONTROLLER, encoding="utf-8")
        (ctl / f"{root.id}ControllerActions.js").write_text(ACTIONS, encoding="utf-8")
        created.append(str(ctl))
    if spec_dir:
        spec_dir = pathlib.Path(spec_dir)
        spec_dir.mkdir(parents=True, exist_ok=True)
        (spec_dir / f"{root.id}.spec").write_text(format_spec(root), encoding="utf-8")
    return {"form_dir": str(folder), "widgets": len(widgets), "controllers_created": created,
            "warnings": ctx.warnings, "problems": catalogue.problems()}
