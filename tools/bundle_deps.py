"""Copy the parts of Saywright's three companion projects that it runs on into lib/, so a clone of this repo is complete.

    python tools/bundle_deps.py          refresh lib/ from ../visualizer-voice, ../visualizer-copilot, ../viz2react
    python tools/bundle_deps.py --check  only say whether lib/ differs from them (exit 1 if it does)
    python tools/bundle_deps.py --starter [project folder]
                                         snapshot a Visualizer project as starter/<name> (default workspace/AvenzaBank):
                                         setup.ps1 copies it into workspace/ on a new machine, where the app opens it first

Run it before committing whenever one of the three changed. On the machine where they are developed, Saywright uses them
directly (deps.py, paths.mjs); lib/ is what everyone else runs. Only what the app loads is copied: no work folders, tests,
notes, client material, or files taken from Temenos's install (visualizer-copilot/knowledge/raw).
"""
import filecmp
import pathlib
import shutil
import sys

SW = pathlib.Path(__file__).resolve().parents[1]
SRC = SW.parent
LIB = SW / "lib"

# project -> files and folders it needs at run time (folders copied whole, minus __pycache__)
PARTS = {
    "visualizer-voice": ["voice", "data/train/synthetic.jsonl", "data/train/sessions.jsonl"],
    "visualizer-copilot": ["vcp", "knowledge/visualizer_catalog.json"],
    "viz2react": ["src", "runtime", "package.json", "package-lock.json"],
}
SKIP = {"__pycache__", "node_modules", ".DS_Store"}


def files():
    """(source, target) for every file to bundle."""
    for project, parts in PARTS.items():
        for part in parts:
            src = SRC / project / part
            if not src.exists():
                raise SystemExit(f"Missing {src}: bundle from the machine where {project} is developed.")
            items = [src] if src.is_file() else [f for f in src.rglob("*") if f.is_file()]
            for f in items:
                if SKIP & set(f.relative_to(SRC).parts) or f.suffix == ".pyc":
                    continue
                yield f, LIB / f.relative_to(SRC)


# Visualizer's caches and build output (it rebuilds them), and a nested sample project: not part of a starter
STARTER_SKIP = {".backup", ".cacheDependency.json", ".cacheEntities.json", ".webapps", ".cordova", ".intellisense",
                "jssrc", "binaries", "Sample", "__pycache__"}


def starter(project):
    project = pathlib.Path(project).resolve()
    if not (project / "projectProperties.json").exists() or not (project / "themes").is_dir():
        raise SystemExit(f"{project} is not a Visualizer project (no projectProperties.json or themes/).")
    target = SW / "starter" / project.name
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(project, target, ignore=lambda d, names: [n for n in names if n in STARTER_SKIP])
    n = sum(1 for f in target.rglob("*") if f.is_file())
    size = sum(f.stat().st_size for f in target.rglob("*") if f.is_file())
    print(f"starter/{project.name}: {n} files, {size / 1e6:.1f} MB.")


def main():
    if "--starter" in sys.argv:
        rest = sys.argv[sys.argv.index("--starter") + 1:]
        starter(rest[0] if rest else SW / "workspace" / "AvenzaBank")
        return
    check = "--check" in sys.argv
    pairs = list(files())
    wanted = {t for _s, t in pairs}
    changed = [t for s, t in pairs if not t.exists() or not filecmp.cmp(s, t, shallow=False)]
    stale = [f for f in LIB.rglob("*") if f.is_file() and f not in wanted and f.name != "README.md"
             and not SKIP & set(f.relative_to(LIB).parts)] if LIB.exists() else []
    if check:
        for t in changed:
            print("differs:", t.relative_to(SW))
        for f in stale:
            print("not in the source any more:", f.relative_to(SW))
        print("lib/ is up to date." if not changed and not stale else f"{len(changed) + len(stale)} files differ: run python tools/bundle_deps.py")
        sys.exit(1 if changed or stale else 0)
    for s, t in pairs:
        if t in changed:
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, t)
    for f in stale:
        f.unlink()
    print(f"lib/: {len(pairs)} files, {len(changed)} copied, {len(stale)} removed.")


if __name__ == "__main__":
    main()
