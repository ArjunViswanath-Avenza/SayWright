"""One design session: the form being built, undo history, and the training-data log.

Every command is appended to data/sessions/<date>_<form>.jsonl as one record:
  utterance, source (voice|typed), path (rules|model), ops, outline_before, selected, ok, say, timings.
An undo appends {"event": "undo", "undoes": <seq>}: a free "this was wrong" label.
An export appends {"event": "export"}: everything not undone was kept.
Those records are the (form state, command) -> ops pairs to fine-tune on later.
"""
import datetime
import json
import pathlib
import time

from vcp.spec import format_spec, parse_spec
from vcp.validate import validate_tree

from . import interpret, patterns, rules
from .examples import Examples
from .ops import OpError, apply, default_parent, new_form, outline, to_json

DATA = pathlib.Path(__file__).resolve().parents[1] / "data"


class Session:
    def __init__(self, catalogue, form_id="frmNewForm", channel="desktop"):
        self.cat, self.channel = catalogue, channel
        self.components = sorted(catalogue.components)
        self.examples = Examples()
        self.start(form_id)

    def start(self, form_id, root=None):
        self.root = root or new_form(form_id)
        self.history, self.selected, self.last, self.seq = [], None, None, 0
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        (DATA / "sessions").mkdir(parents=True, exist_ok=True)
        self.log_path = DATA / "sessions" / f"{stamp}_{self.root.id}.jsonl"

    def _log(self, record):
        record["ts"] = datetime.datetime.now().isoformat(timespec="seconds")
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def _errors(self, root):
        return [i.message for i in validate_tree(root, self.cat, self.channel, strict=True) if i.level == "error"]

    def _check(self, root, baseline=()):
        """Errors the change introduced (ones already in the form before it don't block new edits)."""
        return "; ".join(e for e in self._errors(root) if e not in baseline)

    def state(self):
        return {"form": self.root.id, "tree": to_json(self.root), "spec": format_spec(self.root),
                "selected": self.selected, "last": self.last, "can_undo": bool(self.history),
                "log": self.log_path.name}

    def select(self, wid):
        self.selected = wid
        return self.state()

    def undo(self):
        if not self.history:
            return {"say": "Nothing to undo.", "ok": False}
        self.root, self.selected, self.last, seq = self.history.pop()
        self._log({"event": "undo", "undoes": seq})
        return {"say": "Undone.", "ok": True}

    def handle(self, utterance, source="typed", stt_ms=None, allow_model=True):
        t0 = time.time()
        before = outline(self.root)
        baseline = set(self._errors(self.root))
        check = lambda r: self._check(r, baseline)  # noqa: E731
        path, llm, say, parsed = "rules", None, "", None
        if patterns.compound(utterance):     # add-with-spoken-id or several properties: the line rules would misread it
            parsed = patterns.parse(utterance, self.root, self.selected, self.last, self.components)
            if parsed is not None:
                path, say = "patterns", parsed.get("say", "")
        if parsed is None:
            parsed = rules.parse(utterance, self.root, self.selected, self.last, self.components)
            path = "rules"
        if parsed is None:
            parsed = patterns.parse(utterance, self.root, self.selected, self.last, self.components)
            if parsed is not None:
                path, say = "patterns", parsed.get("say", "")
        if parsed is None and not allow_model:
            # the local model takes minutes on a CPU: the caller asks the user first (nothing changed, nothing logged)
            return {"say": "I don't know that sentence as a command. Rephrase it, or ask the local model (slow: about 2-3 minutes).",
                    "ok": False, "path": "needs_model", "needs_model": True, "ops": [], "ms": round((time.time() - t0) * 1000), "llm": None}
        if parsed is None:
            path = "model"
            ops, say, llm = interpret.interpret(utterance, self.root, self.selected, self.components, check=check,
                                                resolve=self._resolve_roles,
                                                examples=self.examples.similar(utterance))
            parsed = {"kind": "ops", "ops": ops}
        kind = parsed["kind"]
        if kind == "undo":
            return self.undo()
        if kind == "select":
            self.selected = parsed["id"]
            return {"say": f"Selected {parsed['id']}.", "ok": True}
        if kind == "new_form":
            self.start(parsed["id"])
            return {"say": f"Started a new form {parsed['id']}.", "ok": True, "new_form": True}
        if kind == "export":
            return {"say": "Exporting.", "ok": True, "export": True}

        ops, ok, error = self._resolve_roles(parsed["ops"]), False, ""
        if not ops and path == "patterns" and say:
            ok = True       # understood, and the form already looks like that ("already side by side")
        elif not ops:
            error = say or "I did not understand that."
        else:
            try:
                root, touched = self.root, self.last
                for op in ops:
                    root, touched = apply(root, _pin(root, op, self.selected), self.selected)
                error = check(root)
                if not error:
                    self.seq += 1
                    self.history.append((self.root, self.selected, self.last, self.seq))
                    self.root, self.last, ok = root, touched, True
                    # a new container becomes the place new widgets go; a row made to put existing widgets side
                    # by side does not (the next "add a button" belongs below it, not squeezed into it)
                    if any(op.get("op") == "add" and op.get("type") == "flex" for op in ops) \
                            and not any(op.get("op") == "move" for op in ops):
                        self.selected = touched
            except OpError as e:
                error = str(e)
        if ok and not say:
            say = _describe(ops)
        if ok and ops:
            say += _overflow_note(self.root)
        if source == "voice" and utterance.rstrip().endswith(("...", "…")):
            say += " (It sounded cut off: keep holding Space until you finish the sentence.)"
        record = {"seq": self.seq if ok and ops else None, "utterance": utterance, "source": source, "stt_ms": stt_ms,
                  "path": path, "ops": ops, "ok": ok, "error": error, "say": say, "outline_before": before,
                  "selected": self.selected, "ms": round((time.time() - t0) * 1000), "llm": llm}
        self._log(record)
        return {"say": say if ok else f"Not changed: {error}", "ok": ok, "path": path, "ops": ops,
                "ms": record["ms"], "llm": llm}

    def edit(self, ops, label):
        """Ops from a properties panel: same validation, undo and log as a command, with source "panel".
        Panel records are not training examples (no real utterance); make_dataset only takes voice/typed."""
        t0 = time.time()
        before = outline(self.root)
        baseline = set(self._errors(self.root))
        ops = self._resolve_roles(ops)
        try:
            root, touched = self.root, self.last
            for op in ops:
                root, touched = apply(root, _pin(root, op, self.selected), self.selected)
            error = self._check(root, baseline)
        except OpError as e:
            error = str(e)
        ok = not error
        if ok:
            self.seq += 1
            self.history.append((self.root, self.selected, self.last, self.seq))
            self.root, self.last = root, touched
            renamed = next((op["to"] for op in ops if op.get("op") == "rename"), None)
            if renamed:
                self.selected = renamed
        say = (_describe(ops) + _overflow_note(self.root)) if ok else f"Not changed: {error}"
        self._log({"seq": self.seq if ok else None, "utterance": label, "source": "panel", "stt_ms": None,
                   "path": "panel", "ops": ops, "ok": ok, "error": error, "say": say, "outline_before": before,
                   "selected": self.selected, "ms": round((time.time() - t0) * 1000), "llm": None})
        return {"say": say, "ok": ok, "path": "panel", "ops": ops}

    def replay(self, log_path):
        """Rebuild a session from its log (applied commands minus undos) and keep logging to it.

        The starting form is the log's {"event": "start", "spec": ...} record (a reopened saved form), else an empty
        form. Logs written before start records existed may begin from a saved form anyway; when replaying them from
        empty fails, they are replayed again from that form's saved spec (data/specs/<form>.spec)."""
        log_path = pathlib.Path(log_path)
        form_id = log_path.stem.split("_", 2)[-1]
        records = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        start = next((r for r in records if r.get("event") == "start" and r.get("spec")), None)
        bases = [parse_spec(start["spec"])] if start else [None]
        saved = DATA / "specs" / f"{form_id}.spec"
        if not start and saved.exists():
            bases.append(parse_spec(saved.read_text(encoding="utf-8")))
        error = None
        for base in bases:
            self.start(form_id, base)
            self.log_path = log_path
            try:
                self._replay_records(records)
                return self.state()
            except OpError as e:
                error = e
        raise error

    def _replay_records(self, records):
        for r in records:
            if r.get("event") == "undo" and self.history:
                self.root, self.selected, self.last, _seq = self.history.pop()
            elif r.get("ok") and r.get("ops"):
                root, touched = self.root, self.last
                for op in r["ops"]:
                    root, touched = apply(root, op, r.get("selected"))
                self.history.append((self.root, self.selected, self.last, r["seq"]))
                self.root, self.last, self.selected, self.seq = root, touched, r.get("selected"), r["seq"]

    roles = {}

    def _resolve_roles(self, ops):
        out = []
        for op in ops:
            skin = (op.get("attrs") or {}).get("skin")
            if isinstance(skin, str) and (skin.startswith("role:") or skin in self.roles):
                role = skin[5:] if skin.startswith("role:") else skin
                attrs = dict(op["attrs"])
                if role in self.roles:
                    attrs["skin"] = self.roles[role]
                else:
                    attrs.pop("skin")
                op = {**op, "attrs": attrs}
            out.append(op)
        return out

    def mark_export(self, info):
        self._log({"event": "export", **info})

    def load_spec(self, text):
        self.start("tmp", parse_spec(text))
        # the log's starting point: without it a replay rebuilds this form from empty and its edits fail
        self._log({"event": "start", "spec": format_spec(self.root)})
        return self.state()


def _pin(root, op, selected):
    """An add without a parent goes into the selected container. Write that container into the op, so the log says
    where the widget went: replay only knows the selection AFTER each command, and a new flex selects itself, which
    once put every replayed flex into flxMain (frmLoginNew, 2026-11-02)."""
    if op.get("op") == "add" and not op.get("parent"):
        op["parent"] = default_parent(root, selected).id
    return op


def _overflow_note(root):
    """Warn when a horizontal flex's children (widths + left gaps, in %) add up to more than 100%."""
    notes = []

    def pct(v):
        return float(v[:-1]) if isinstance(v, str) and v.endswith("%") else 0.0

    def visit(n):
        if n.type in ("flex", "scrollflex") and n.attrs.get("layout") == "horizontal" and n.children:
            total = sum(pct(c.attrs.get("w")) + pct(c.attrs.get("left")) for c in n.children)
            if total > 100.5:
                notes.append(f"{n.id}'s widgets now take {total:g}% of its width, so they will not fit on one line")
        elif n.type in ("flex", "scrollflex", "form"):
            for c in n.children:      # stacked widgets: width plus left offset must stay within the container
                total = pct(c.attrs.get("w")) + pct(c.attrs.get("left"))
                if total > 100.5:
                    notes.append(f"{c.id} is {total:g}% wide including its left offset, so it runs past {n.id}'s edge")
        for c in n.children:
            visit(c)

    visit(root)
    return (" Note: " + "; ".join(notes) + ".") if notes else ""


def _describe(ops):
    parts = []
    for op in ops:
        k = op.get("op")
        if k == "add":
            label = (op.get("attrs") or {}).get("text") or (op.get("attrs") or {}).get("placeholder") or ""
            parts.append(f"added {op.get('type')}" + (f" '{label}'" if label else ""))
        elif k == "set":
            parts.append(f"updated {op.get('id')}")
        elif k == "remove":
            parts.append(f"removed {op.get('id')}")
        elif k == "move":
            parts.append(f"moved {op.get('id')}")
        elif k == "rename":
            parts.append(f"renamed to {op.get('to')}")
    s = ", ".join(parts) or "done"
    return s[:1].upper() + s[1:] + "."
