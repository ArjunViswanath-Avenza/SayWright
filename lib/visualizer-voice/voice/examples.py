"""Worked examples for the model: the training commands most similar to the one just spoken.

Drawn from data/train/*.jsonl (synthetic examples, plus verified commands from real sessions), searched by
BM25 over the command text. Short forms are preferred so the prompt stays small.
"""
import json
import pathlib

from vcp.retrieve import Index

TRAIN = pathlib.Path(__file__).resolve().parents[1] / "data" / "train"
MAX_OUTLINE = 700   # characters; longer examples cost too much prompt time on CPU


class Examples:
    def __init__(self, exclude_forms=()):
        self.rows = []
        for f in (TRAIN / "synthetic.jsonl", TRAIN / "sessions.jsonl"):
            if not f.exists():
                continue
            for line in f.read_text(encoding="utf-8").splitlines():
                r = json.loads(line)
                if len(r["outline"]) <= MAX_OUTLINE and r.get("verified", True) and r["form"] not in exclude_forms:
                    self.rows.append(r)
        self.index = Index({str(i): r["command"] for i, r in enumerate(self.rows)}) if self.rows else None

    def similar(self, command, k=1):
        """[(user message, assistant reply)] for the k most similar examples.

        Each example's form is cut to the lines its ops touch (plus the form and its main flex): prompt
        reading is the slow part on CPU, and the model only needs to see how the ids are used."""
        if not self.index:
            return []
        out = []
        for key, _score in self.index.search(command, k=k):
            r = self.rows[int(key)]
            ids = {v for op in r["ops"] for k2, v in op.items() if k2 in ("id", "parent", "after", "to") and isinstance(v, str)}
            lines = r["outline"].splitlines()
            kept = [l for i, l in enumerate(lines) if i < 2 or any(f" {wid}" in l for wid in ids)]
            user = f"Form (excerpt):\n" + "\n".join(kept) + f"\nSelected: {r.get('selected') or 'none'}\nCommand: {r['command']}"
            out.append((user, json.dumps({"ops": r["ops"], "say": "Done."}, ensure_ascii=False)))
        return out
