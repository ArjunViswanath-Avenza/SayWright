"""Read and write Visualizer .sm widget files exactly as Visualizer does."""
import json
import pathlib
import random
import uuid


def read_json(path):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def dumps(obj, ascii_only=True):
    # Visualizer writes sorted keys, 4-space indent, CRLF, no trailing newline.
    text = json.dumps(obj, indent=4, sort_keys=True, ensure_ascii=ascii_only)
    return text.replace("\n", "\r\n")


def write_json(path, obj):
    pathlib.Path(path).write_bytes(dumps(obj).encode("utf-8"))


def new_kuid():
    # Widget kuids are 32 chars: a letter a-j followed by 31 hex digits.
    return random.choice("abcdefghij") + uuid.uuid4().hex[1:]


def read_sm(folder):
    """Return {widget id: widget dict} for one .sm folder."""
    widgets = {}
    for f in sorted(pathlib.Path(folder).glob("*.json")):
        w = read_json(f)
        if "id" in w and "wType" in w:
            widgets[w["id"]] = w
    return widgets
