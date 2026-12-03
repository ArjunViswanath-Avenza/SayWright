# lib/: Saywright's companion packages, bundled

Saywright runs on three companion projects. They are developed in separate folders beside `saywright/`, and the parts the app loads are copied here so that a clone of this repo runs on its own:

| Folder | What Saywright uses it for |
| --- | --- |
| `visualizer-voice/voice` | Command rules and patterns, the local-model fallback, Whisper speech to text, edit operations, session logs |
| `visualizer-voice/data/train` | Example commands shown to the local model |
| `visualizer-copilot/vcp` | Form Spec, validator, and `.sm` writer |
| `visualizer-copilot/knowledge/visualizer_catalog.json` | Widget catalogue |
| `viz2react/src`, `viz2react/runtime` | Visualizer project to React: the live canvas and Export React |

Don't edit these copies; changes made here are lost the next time they are refreshed. On the machine where the companion projects live, run `python tools/bundle_deps.py` to refresh this folder before committing. `--check` only reports what differs.

`setup.ps1` installs viz2react's Node packages into `lib/viz2react/node_modules`, which git ignores.
