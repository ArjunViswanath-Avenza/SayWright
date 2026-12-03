"""Voice Form Designer: spoken commands -> edit operations on a Form Spec -> Visualizer .sm."""
import pathlib
import sys

# Reuse the Form Spec, validator and generator from the Visualizer Copilot project.
COPILOT = pathlib.Path(__file__).resolve().parents[2] / "visualizer-copilot"
if str(COPILOT) not in sys.path:
    sys.path.insert(0, str(COPILOT))
