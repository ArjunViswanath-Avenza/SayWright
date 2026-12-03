"""Per-project lookups: skins, components and segment row templates.

The Spec refers to these by readable name; the .sm files store kuids.
"""
import json
import pathlib

from .sm_io import read_json, read_sm


class Catalogue:
    def __init__(self, project):
        self.project = pathlib.Path(project)
        self.skins = {}          # kuid -> {name, wType}
        self.skin_by_name = {}   # name -> kuid
        self.components = {}     # name -> {kuid, widgets: [{id, kuid, wType, isRoot}]}
        self.comp_by_kuid = {}   # root kuid -> name
        self.templates = {}      # "channel/folder" -> {root, kuid}
        self.tmpl_by_kuid = {}   # root kuid -> "channel/folder"
        self._load_skins()
        self._load_components()
        self._load_templates()

    def _load_skins(self):
        for f in sorted(self.project.glob("themes/*/*.json")):
            try:
                s = read_json(f)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            kuid = s.get("kuid")
            if not kuid:
                continue
            name = f.stem
            self.skins[kuid] = {"name": name, "wType": s.get("wType")}
            self.skin_by_name.setdefault(name, kuid)

    @staticmethod
    def _root(widgets):
        """The top widget below any wrapper Form (component models have one)."""
        body = {k: w for k, w in widgets.items() if w["wType"] != "Form"}
        roots = [w for w in body.values() if w.get("parent") not in body]
        return body, (roots[0] if len(roots) == 1 else None)

    def problems(self):
        """Project defects that stop Visualizer from opening the project at all."""
        out = []
        for folder in sorted(p for p in self.project.glob("userwidgets/*") if p.is_dir()):
            # Visualizer's Component.scanAll reads viewData.json when there is no
            # userwidgetmodel.sm and crashes on `views.length` if neither exists.
            if not (folder / "userwidgetmodel.sm").is_dir() and not (folder / "viewData.json").is_file():
                out.append(f"userwidgets/{folder.name} has neither userwidgetmodel.sm nor viewData.json; "
                           "Visualizer fails to open the project ('Cannot build graph dependencies')")
        for sm in sorted(self.project.glob("templates/*/segments/*.sm")):
            channel = sm.parent.parent.name
            for w in read_sm(sm).values():
                name = ((w.get("controllerInfo") or {}).get("default") or {}).get("name")
                if w["wType"] != "Form" and name and not (self.project / "controllers" / channel / name).is_dir():
                    out.append(f"templates/{channel}/segments/{sm.name}: controller {name} is missing; "
                               "the live preview build fails (kvmodules.js)")
        return out

    def _load_components(self):
        for model in sorted(self.project.glob("userwidgets/*/userwidgetmodel.sm")):
            name = model.parent.name
            all_widgets = read_sm(model)
            widgets, root = self._root(all_widgets)
            if root is None:
                continue
            wrapper = next((w for w in all_widgets.values() if w["wType"] == "Form"), {})
            entry = {"kuid": root["kuid"], "masterType": wrapper.get("masterType", 0), "widgets": []}
            for w in widgets.values():
                entry["widgets"].append({
                    "id": w["id"], "kuid": w["kuid"], "wType": w["wType"],
                    "isRoot": w is root,
                })
            self.components[name] = entry
            self.comp_by_kuid[root["kuid"]] = name

    def _load_templates(self):
        for sm in sorted(self.project.glob("templates/*/segments/*.sm")):
            widgets = read_sm(sm)
            _body, root = self._root(widgets)
            wrapper = next((w for w in widgets.values() if w["wType"] == "Form"), None)
            if root is None or wrapper is None:
                continue
            # Segments point at a template by its wrapper Form's kuid (rowTemplateId),
            # and by the top flex's widget id (rowtemplate).
            key = f"{sm.parent.parent.name}/{sm.stem}"
            self.templates[key] = {"root": root["id"], "kuid": wrapper["kuid"]}
            self.tmpl_by_kuid[wrapper["kuid"]] = key

    # --- lookups used by the codecs ---

    def skin_name(self, kuid):
        info = self.skins.get(kuid)
        return info["name"] if info else kuid

    def skin_kuid(self, name):
        return self.skin_by_name.get(name, name)

    def template_kuid_for_root(self, channel, root_id):
        for key, t in self.templates.items():
            if key.startswith(channel + "/") and t["root"] == root_id:
                return t["kuid"]
        return None

    def summary(self):
        return {
            "skins": len(self.skins),
            "components": len(self.components),
            "templates": len(self.templates),
        }
