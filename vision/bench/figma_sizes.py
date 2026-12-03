"""Tablet/phone fidelity harness: build Figma screens on the 8771 test app from the cache, run the quality step,
score shown texts against each Figma frame (fit.score + per-text detail).

  SAYWRIGHT_HOME=<test app home> SIZES=exact|shared python figma_sizes.py <out dir> [screen numbers]   (default all 12)
  python order.py <out dir>      the table: mean px per size, texts > 16 px off, order flips, check problems
Builds the 12 Avenza onboarding screens (Fitness app file J8he6B5PNIVKtlBEPk0NWZ) from the Figma cache, never the API.
"""
import json, os, pathlib, subprocess, sys, time, urllib.request

SW = pathlib.Path(r"C:/Projects/LLM/Learn/saywright")
sys.path.insert(0, str(SW / "vision"))
import figma, fit  # noqa: E402

HOME = pathlib.Path(os.environ["SAYWRIGHT_HOME"])     # the test app's home (its work/figma cache and canvas)
KEY = "J8he6B5PNIVKtlBEPk0NWZ"
DESK = [f"{190 + i}:2" for i in range(12)]
TAB = [f"{204 + i}:2" for i in range(12)]
MOB = ["188:3", "188:88", "188:209", "188:319", "188:421", "188:536", "188:619", "188:831", "188:898", "188:1001", "188:1179", "188:1274"]
API = os.environ.get("SAYWRIGHT_API", "http://127.0.0.1:8771")


def call(path, body=None, timeout=900):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(API + path, data=data, headers={"content-type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def link(fid):
    return f"https://www.figma.com/design/{KEY}/x?node-id={fid.replace(':', '-')}"


client = figma.Client(HOME / "work" / "figma")


def frame(fid):
    lay = figma.Layers(figma.frames_in(client.node(KEY, fid, False))[0])
    return round(lay.W), fit.frame_items(lay)


def detail(shown, fr):
    texts, leaves, out = fr["texts"], {i: b for i, b in shown.items() if b["text"]}, []
    shift = fit.offset(shown, texts, list(leaves))
    got = []
    for ft in texts:
        c = [(i, b) for i, b in leaves.items() if fit.norm(b["text"]) == fit.norm(ft["text"])]
        if c:
            i, b = min(c, key=lambda x: abs(x[1]["box"][1] + shift - ft["box"][1]) + abs(x[1]["box"][0] - ft["box"][0]))
            got.append((ft, i, b["tbox"] or b["box"]))
        else:
            out.append({"text": ft["text"][:40], "missing": True, "fbox": ft["box"]})
    if not got:
        return out
    first = min(got, key=lambda g: g[0]["box"][1])
    dy0 = first[0]["box"][1] - first[2][1]
    for ft, i, sb in got:
        d = abs(ft["box"][0] - sb[0]) + abs(ft["box"][1] - dy0 - sb[1])
        out.append({"text": ft["text"][:40], "id": i, "d": round(d), "dx": round(sb[0] - ft["box"][0]), "dy": round(sb[1] + dy0 - ft["box"][1]),
                    "fbox": [round(v) for v in ft["box"]], "sbox": [round(v) for v in sb]})
    return out


def main():
    out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    which = [int(x) for x in sys.argv[2:]] or list(range(1, 13))
    summary = {}
    for n in which:
        t0 = time.time()
        name = f"fid {n:02d}"
        res = call("/api/figma/build", {"links": {"desktop": link(DESK[n - 1]), "tablet": link(TAB[n - 1]), "mobile": link(MOB[n - 1])}, "name": name, "sizes": os.environ.get("SIZES", "shared")})
        if not res.get("ok"):
            summary[n] = {"error": res.get("say")}; print(n, res.get("say"), flush=True); continue
        lines, failed = res["lines"], []
        for i, line in enumerate(lines):
            r = call("/api/command", {"text": line, "source": "image", "refresh": i == len(lines) - 1})
            if not r.get("ok"):
                failed.append(line[:80])
        t_build = time.time()
        check = call("/api/agent/check", {})
        form = res["form"]
        (out / f"{n:02d}.prompt.txt").write_text("\n".join(lines), encoding="utf-8")
        frames = {"desk": frame(DESK[n - 1]), "tab": frame(TAB[n - 1]), "mob": frame(MOB[n - 1])}
        widths = ",".join(str(w) for w, _ in frames.values()) + ",360"
        done = subprocess.run(["node", str(SW / "vision" / "boxes.mjs"), str(HOME / "work" / "canvas"), form, widths], capture_output=True, text=True, encoding="utf-8")
        boxes = json.loads(done.stdout)
        rec = {"form": form, "lines": len(lines), "failed": failed, "build_s": round(t_build - t0), "total_s": round(time.time() - t0),
               "check": {w: v["problems"] for w, v in (check.get("widths") or {}).items()}, "fitted": check.get("fitted")}
        for k, (w, fr) in frames.items():
            det = detail(boxes[str(w)], fr)
            rec[k] = {"score": fit.score(boxes[str(w)], fr), "off16": sum(1 for d in det if d.get("d", 0) > 16), "missing": sum(1 for d in det if d.get("missing"))}
            (out / f"{n:02d}.{k}.json").write_text(json.dumps(det, indent=0), encoding="utf-8")
        json.dump(boxes, open(out / f"{n:02d}.boxes.json", "w"))
        json.dump(check, open(out / f"{n:02d}.check.json", "w"), indent=0)
        summary[n] = rec
        print(n, form, {k: (rec[k]["score"] or {}).get("mean") for k in ("desk", "tab", "mob")},
              {k: (rec[k]["off16"], rec[k]["missing"]) for k in ("desk", "tab", "mob")}, rec["check"], f"{rec['total_s']}s", flush=True)
        json.dump(summary, open(out / "summary.json", "w"), indent=1)


if __name__ == "__main__":
    main()
