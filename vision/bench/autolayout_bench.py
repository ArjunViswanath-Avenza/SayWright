"""Auto Layout trial bench: Figma frames (from the cache) -> autolayout.build -> .sm form -> viz2react render -> scored
against the frames like figma_sizes.py, plus the quality check. No server, no Figma calls.

  SAYWRIGHT_HOME=<test app home> python autolayout_bench.py <out dir> [screen numbers]   (default 1 7 10)
"""
import hashlib, json, os, pathlib, shutil, subprocess, sys, time

SW = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SW / "vision"), str(SW)]
from deps import dep  # noqa: E402
sys.path.insert(0, str(dep("visualizer-voice")))
import voice  # noqa: E402,F401  (puts visualizer-copilot on sys.path)
import figma, fit, autolayout  # noqa: E402
from vcp.catalogue import Catalogue  # noqa: E402
from vcp import templates as tmpl_mod  # noqa: E402
from vcp.sm_io import read_json, write_json  # noqa: E402
from vcp.validate import validate_tree  # noqa: E402
from voice.export import export  # noqa: E402
from voice.skins import Skins  # noqa: E402
from skinmaker import SkinMaker  # noqa: E402

HOME = pathlib.Path(os.environ["SAYWRIGHT_HOME"])
VIZ_HOME = pathlib.Path(os.environ.get("VIZ_HOME", "C:/Program Files/Visualizer"))
VIZ_BUNDLES = pathlib.Path(os.environ.get("VIZ_BUNDLES", str(dep("visualizer-copilot") / "work" / "viz-ws" / "bundles")))
KEY = "J8he6B5PNIVKtlBEPk0NWZ"
DESK = [f"{190 + i}:2" for i in range(12)]
TAB = [f"{204 + i}:2" for i in range(12)]
MOB = ["188:3", "188:88", "188:209", "188:319", "188:421", "188:536", "188:619", "188:831", "188:898", "188:1001", "188:1179", "188:1274"]


def main():
    out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    which = [int(x) for x in sys.argv[2:]] or [1, 7, 10]
    base = pathlib.Path(os.environ.get("BENCH_PROJECT", HOME / "workspace" / "AvenzaBank"))
    proj = out / base.name
    if not proj.exists():
        shutil.copytree(base, proj, ignore=shutil.ignore_patterns(".git", ".webapps", ".backup", ".cache*"))
    lib = out / "skins"
    if not lib.exists():
        shutil.copytree(os.environ.get("BENCH_SKINS", HOME / "data" / "skins"), lib)     # the skins this project already got from Saywright
    (out / "images").mkdir(exist_ok=True)
    for f in (HOME / "data" / "images").glob("fig*.png"):
        if not (out / "images" / f.name).exists():
            shutil.copy(f, out / "images" / f.name)
    fdir = proj / "resources" / "fonts" / "Desktop_web"
    fdir.mkdir(parents=True, exist_ok=True)
    shutil.copy(SW / "assets" / "fonts" / "Inter-Regular.ttf", fdir / "Inter-Regular.ttf")
    fonts = {} if os.environ.get("NO_FONT") else {"Inter": "Inter-Regular"}
    cat = Catalogue(proj)
    templates = tmpl_mod.build([proj / "forms", SW / "workspace" / "AvenzaBank" / "forms"])[0]
    skins = Skins(cat, proj, templates)
    maker = SkinMaker(proj, proj, lib, cat, skins, read_json, write_json)
    images = {f.name for f in (out / "images").glob("*.png")}
    client = figma.Client(HOME / "work" / "figma")
    summary = {}
    for n in which:
        t0 = time.time()
        frames = [(size, figma.frames_in(client.node(KEY, fid, False))[0]) for size, fid in (("desktop", DESK[n - 1]), ("tablet", TAB[n - 1]), ("mobile", MOB[n - 1]))]
        form = f"frmAl{n:02d}"
        # complex parts as pictures, like the server: Figma's export or the drawing the app made (fig<sha>d.png)
        pictures, decisions = {}, {}
        _r, dry = autolayout.build(frames, KEY, lambda wt, look: "x", set(), "frmDry")
        if os.environ.get("NO_PICTURES"):          # every complex part built as widgets: the build before pictures
            decisions = {reg["id"]: "widgets" for reg in dry["regions"]}
        else:
            for reg in dry["regions"]:
                nm = f"fig{hashlib.sha1(f'{KEY}:{reg['id']}:{reg['kind']}:region'.encode()).hexdigest()[:10]}.png"
                for cand in (nm, nm[:-4] + "d.png"):
                    if cand in images:
                        pictures[reg["id"]] = cand
                        break
        root, rep = autolayout.build(frames, KEY, lambda wt, look: maker.create({"wType": wt, **look})[0], images, form, fonts, pictures, decisions)
        for reg in rep["regions"]:
            if reg.get("picture") in images:
                maker.copy_image(reg["picture"], proj)
        errs = [i.message for i in validate_tree(root, cat, "desktop", strict=True) if i.level == "error"]
        for name in rep["icons"].values():
            if name in images:
                maker.copy_image(name, proj)
        info = export(root, cat, proj, template_roots=[proj / "forms", SW / "workspace" / "AvenzaBank" / "forms"])
        t_build = time.time() - t0
        widths = [round(f["absoluteBoundingBox"]["width"]) for _s, f in frames]
        if os.environ.get("VIZ"):
            # Visualizer's own runtime: its headless build (BuildManager, CI mode), then the built app in Chrome
            ws = out
            if not (ws / "bundles").exists():
                shutil.copytree(VIZ_BUNDLES, ws / "bundles")
            hb = proj / "HeadlessBuild.properties"
            if not hb.exists():      # a project copied from git HEAD may not carry it: the app's own project does
                shutil.copy(SW / "workspace" / "AvenzaBank" / "HeadlessBuild.properties", hb)
            txt = hb.read_text(encoding="utf-8")
            txt = "\n".join(("desktopweb=true" if l.strip().startswith("desktopweb=") else l) for l in txt.splitlines())
            hb.write_text(txt, encoding="utf-8")
            cfg = json.dumps({"projectLocation": str(proj), "workspace": str(ws), "projectName": proj.name, "selectedPlatforms": ["desktopweb"],
                              "pluginLocation": str(ws / "bundles"), "ciBuildSource": "CI"})
            r = subprocess.run(["node", "kbuild/BuildManager.js", "console", str(ws), "", "--NODE_APP_INSTANCE=ci", cfg], cwd=VIZ_HOME,
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
            app = ws / "webapps" / proj.name / "temp"
            if "desktopweb .................. COMPLETED" not in r.stdout:
                print(n, "Visualizer build failed", r.stdout[-800:]); continue
            b = subprocess.run(["node", str(SW / "vision" / "vizrun.mjs"), str(app), form, str(out / "viz"), ",".join(map(str, widths + [360]))],
                               capture_output=True, text=True, encoding="utf-8")
            vz = json.loads(b.stdout)
            boxes = vz["widths"]
            if vz["errors"]:
                print(n, "runtime errors", vz["errors"][:3])
        else:
            app = out / "app"
            r = subprocess.run(["node", str(dep("viz2react") / "src" / "cli.js"), str(proj), str(app), "--forms", form], capture_output=True, text=True, encoding="utf-8")
            if r.returncode:
                print(n, "render failed", r.stderr[-500:]); continue
            b = subprocess.run(["node", str(SW / "vision" / "boxes.mjs"), str(app), form, ",".join(map(str, widths + [360]))], capture_output=True, text=True, encoding="utf-8")
            boxes = json.loads(b.stdout)
        if os.environ.get("VIZ"):
            check = {}         # check.mjs reads the viz2react canvas (data-viz); the runtime is scored by its boxes
        else:
            c = subprocess.run(["node", str(SW / "vision" / "check.mjs"), str(app), form, str(out / "checks")], capture_output=True, text=True, encoding="utf-8")
            check = json.loads(c.stdout)["widths"] if not c.returncode else {}
        rec = {"form": form, "widgets": info["widgets"], "errors": errs[:5], "build_s": round(t_build, 1), "counts": rep["sizes"], "notes": rep["notes"][:6],
               "check": {w: sum(len(v) if isinstance(v, list) else (1 if v and k == "overflow" else 0) for k, v in r_.items() if k in ("clipped", "overlaps", "offscreen", "spills", "covered", "overflow")) for w, r_ in check.items()},
               "check_detail": {w: {k: v for k, v in r_.items() if isinstance(v, list) and v and k != "visible"} for w, r_ in check.items()}}
        for (size, frame), w in zip(frames, widths):
            lay = figma.Layers(frame)
            fr = fit.frame_items(lay)
            # an illustration shown as a picture has no widgets inside it to measure: leave its layers out of the score
            fb = frame["absoluteBoundingBox"]
            for reg in rep["regions"]:
                if reg["size"] == size and reg["kind"] == "illustration" and reg.get("picture"):
                    nd = next((d for d in figma.descend(frame) if d.get("id") == reg["id"]), None)
                    if nd:
                        b = nd["absoluteBoundingBox"]
                        rb = [b["x"] - fb["x"], b["y"] - fb["y"], b["x"] - fb["x"] + b["width"], b["y"] - fb["y"] + b["height"]]
                        for k in ("texts", "panels", "images"):
                            fr[k] = [it for it in fr[k] if not fit._inside(it["box"], rb, 2)]
                        for pnl in fr["panels"]:
                            pnl["texts"] = {i for i, t in enumerate(fr["texts"]) if fit._inside(t["box"], pnl["box"])}
            sc = fit.score(boxes[str(w)], fr)
            rec[size] = sc
        json.dump(boxes, open(out / f"{n:02d}.boxes.json", "w"))
        summary[n] = rec
        rec["regions"] = [(r["size"], r["kind"], r["w"], r["h"], r.get("picture")) for r in rep["regions"]]
        print(n, form, rec["widgets"], "widgets", "regions", rec["regions"], {s: (rec[s] or {}).get("mean") for s in ("desktop", "tablet", "mobile")},
              {s: f"{(rec[s] or {}).get('matched')}/{(rec[s] or {}).get('of')}" for s in ("desktop", "tablet", "mobile")}, rec["check"], f"{rec['build_s']}s", rec["errors"][:2], flush=True)
    json.dump(summary, open(out / "summary.json", "w"), indent=1)


if __name__ == "__main__":
    main()
