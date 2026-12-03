"""Where Saywright's three companion packages are: next to this folder on the machine they are developed on
(../visualizer-voice, ../visualizer-copilot, ../viz2react), or bundled inside it (lib/<name>) in a clone of the repo.
tools/bundle_deps.py refreshes lib/ from the companion folders before a push.
"""
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
NAMES = ("visualizer-voice", "visualizer-copilot", "viz2react")


def dep(name):
    """The folder of a companion package: the developed copy beside Saywright first, else the bundled one."""
    for folder in (HERE.parent / name, HERE / "lib" / name):
        if folder.is_dir():
            return folder
    raise SystemExit(f"Saywright cannot find {name}: neither {HERE.parent / name} nor {HERE / 'lib' / name} exists. "
                     f"Run setup.ps1 in {HERE}, or clone the full repo.")
