"""Form Spec v1: parse and format the indented one-line-per-widget format.

    form frmLogin
      flex flxMain  w=100% layout=free
        label lblTitle  text="Sign in" skin=sknTitle b3.top=10dp

Two spaces of indentation per level. Each line is `<type> <id>` followed by
`key=value` pairs. A value is a JSON string ("..."), a JSON array or object,
`~` (remove the property), or a bare token: true/false/null and numbers are
JSON, anything else is a plain string.
"""
import json
import re
from dataclasses import dataclass, field

TYPE_OF = {
    "Form": "form",
    "FlexContainer": "flex",
    "FlexScrollContainer": "scrollflex",
    "Label": "label",
    "RichText": "richtext",
    "Button": "button",
    "Image": "image",
    "TextField": "textbox",
    "TextArea": "textarea",
    "ListBox": "listbox",
    "Calendar": "calendar",
    "Segment": "segment",
    "UserWidgetInstance": "component",
}
WTYPE_OF = {v: k for k, v in TYPE_OF.items()}

class _Delete:
    """The `~` token: property removed. One object, also after copy.deepcopy (Saywright copies the form on every edit; a
    plain object() came back as a different object, so `is DELETE` failed)."""

    def __repr__(self):
        return "~"

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self

    def __reduce__(self):
        return "DELETE"


DELETE = _Delete()

_BARE = re.compile(r"[^\s\"\[\]{}=~][^\s\"]*")
_NUMBER = re.compile(r"-?\d+(\.\d+)?([eE][-+]?\d+)?")
_KEY = re.compile(r"[A-Za-z0-9_.@$\-]+")
_DECODER = json.JSONDecoder()


class SpecError(ValueError):
    pass


@dataclass
class Node:
    type: str
    id: str
    attrs: dict = field(default_factory=dict)
    children: list = field(default_factory=list)
    line: int = 0

    @property
    def wtype(self):
        if self.type.startswith("w:"):
            return self.type[2:]
        if self.type not in WTYPE_OF:
            raise SpecError(f"line {self.line}: unknown widget type '{self.type}'")
        return WTYPE_OF[self.type]

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()


def spec_type(wtype):
    return TYPE_OF.get(wtype, "w:" + wtype)


def format_value(v):
    if v is DELETE:
        return "~"
    if isinstance(v, str):
        if (_BARE.fullmatch(v) and v not in ("true", "false", "null")
                and not _NUMBER.fullmatch(v)):
            return v
        return json.dumps(v, ensure_ascii=False)
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def format_spec(root):
    lines = []

    def emit(node, depth):
        attrs = " ".join(f"{k}={format_value(v)}" for k, v in node.attrs.items())
        lines.append("  " * depth + f"{node.type} {node.id}" + (f"  {attrs}" if attrs else ""))
        for c in node.children:
            emit(c, depth + 1)

    emit(root, 0)
    return "\n".join(lines) + "\n"


def _parse_value(line, pos, lineno):
    ch = line[pos] if pos < len(line) else ""
    if ch in "\"[{":
        try:
            return _DECODER.raw_decode(line, pos)
        except json.JSONDecodeError as e:
            raise SpecError(f"line {lineno}: bad JSON value: {e.msg}") from None
    m = re.compile(r"\S+").match(line, pos)
    if not m:
        raise SpecError(f"line {lineno}: missing value")
    tok = m.group(0)
    if tok == "~":
        return DELETE, m.end()
    if tok in ("true", "false", "null") or _NUMBER.fullmatch(tok):
        return json.loads(tok), m.end()
    return tok, m.end()


def parse_line(text, lineno):
    m = re.compile(r"(\S+)\s+(\S+)").match(text)
    if not m:
        raise SpecError(f"line {lineno}: expected '<type> <id>'")
    node = Node(type=m.group(1), id=m.group(2), line=lineno)
    pos = m.end()
    while True:
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if pos >= len(text) or text[pos] == "#":
            break
        km = _KEY.match(text, pos)
        if not km or km.end() >= len(text) or text[km.end()] != "=":
            raise SpecError(f"line {lineno}: expected key=value at column {pos + 1}")
        key = km.group(0)
        value, pos = _parse_value(text, km.end() + 1, lineno)
        if key in node.attrs:
            raise SpecError(f"line {lineno}: '{key}' given twice")
        node.attrs[key] = value
    return node


def parse_spec(text):
    root, stack = None, []
    for lineno, raw in enumerate(text.splitlines(), 1):
        body = raw.rstrip()
        if not body.strip() or body.lstrip().startswith("#"):
            continue
        indent = len(body) - len(body.lstrip(" "))
        if indent % 2:
            raise SpecError(f"line {lineno}: indentation must be a multiple of 2 spaces")
        depth = indent // 2
        node = parse_line(body.strip(), lineno)
        if depth == 0:
            if root is not None:
                raise SpecError(f"line {lineno}: only one top-level widget is allowed")
            root, stack = node, [node]
            continue
        if root is None or depth > len(stack):
            raise SpecError(f"line {lineno}: indented too far")
        del stack[depth:]
        stack[-1].children.append(node)
        stack.append(node)
    if root is None:
        raise SpecError("empty spec")
    return root
