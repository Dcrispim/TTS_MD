"""Parser for the subset of Mermaid flowchart used by the canvas mode.

Supported: `flowchart|graph <dir>`, nodes with the usual shapes and quoted or markdown
("`...`") labels, `id@{ key: value }` metadata (img, eyebrow, badge, label), `:::tone`,
`class a,b tone`, `subgraph id[Title] ... end` (nested) and links (`-->`, `---`, `-.->`,
`==>`, `-->|label|`, `-- label -->`, chains and `&`). Anything else becomes a warning.
"""

from __future__ import annotations

import re

import yaml

from tts_md.visual.canvas.graph import TONES, Area, Edge, Graph, GraphWarning, Node

HEADER_RE = re.compile(r"^(?:flowchart|graph)(?:\s+(?P<dir>TB|TD|BT|LR|RL))?\s*$", re.I)
ID_RE = re.compile(r"[A-Za-z0-9_]\w*")
BR_RE = re.compile(r"<br\s*/?>", re.I)
SHAPES = (
    ("([", "])", "stadium"),
    ("[(", ")]", "cylinder"),
    ("[[", "]]", "subroutine"),
    ("((", "))", "circle"),
    ("{{", "}}", "hexagon"),
    ("[/", "/]", "parallelogram"),
    ("[\\", "\\]", "parallelogram"),
    ("(", ")", "round"),
    ("[", "]", "rect"),
    ("{", "}", "diamond"),
    (">", "]", "asymmetric"),
)
LINK_TEXT_RE = re.compile(
    r"(?P<open>--|==|-\.)\s+(?P<text>[^|]+?)\s+(?P<close>-{2,}>|={2,}>|\.-+>|-{3,}|={3,}|\.-+)"
)
LINK_RE = re.compile(r"(?P<left><)?(?P<body>-\.+-|-{2,}|={2,})(?P<right>[>ox])?")
PIPE_LABEL_RE = re.compile(r"\s*\|(?P<label>[^|]*)\|")
SUBGRAPH_RE = re.compile(r"^subgraph\s+(?P<rest>.+)$")
IGNORED = ("style", "linkStyle", "click", "classDef")
META_KEYS = {"img", "image", "eyebrow", "badge", "label", "shape"}


class _Syntax(ValueError):
    pass


def parse_flowchart(lines: list[str], first_line_no: int = 1) -> Graph:
    graph = Graph()
    parser = _Parser(graph)
    statements = _statements(lines, first_line_no, graph)
    started = False
    for line_no, text in statements:
        if not started:
            started = True
            header = HEADER_RE.match(text)
            if header:
                direction = (header.group("dir") or "TB").upper()
                graph.direction = "TB" if direction == "TD" else direction
                continue
        try:
            parser.statement(text, line_no)
        except _Syntax as exc:
            graph.warnings.append(GraphWarning(line_no, f"{text!r}: {exc}"))
    for area in parser.open_areas[::-1]:
        graph.warnings.append(GraphWarning(area.line_no, f"subgraph {area.id!r} without 'end'"))
    return graph


def _statements(lines: list[str], first: int, graph: Graph) -> list[tuple[int, str]]:
    """Join quoted labels that span lines, drop comments, split on `;`."""
    result: list[tuple[int, str]] = []
    buffer = ""
    start = first
    for offset, raw in enumerate(lines):
        line_no = first + offset
        if not buffer:
            stripped = raw.strip()
            if not stripped or stripped.startswith("%%"):
                continue
            start = line_no
            buffer = stripped
        else:
            buffer += "\n" + raw.strip()
        if buffer.count('"') % 2:
            continue
        for part in _split_semicolons(buffer):
            if part.strip():
                result.append((start, part.strip()))
        buffer = ""
    if buffer:
        graph.warnings.append(GraphWarning(start, "unclosed quote; statement ignored"))
    return result


def _split_semicolons(text: str) -> list[str]:
    parts, current, quoted = [], "", False
    for char in text:
        if char == '"':
            quoted = not quoted
        if char == ";" and not quoted:
            parts.append(current)
            current = ""
        else:
            current += char
    parts.append(current)
    return parts


class _Parser:
    def __init__(self, graph: Graph) -> None:
        self.graph = graph
        self.open_areas: list[Area] = []

    @property
    def area(self) -> str | None:
        return self.open_areas[-1].id if self.open_areas else None

    def warn(self, line_no: int, message: str) -> None:
        self.graph.warnings.append(GraphWarning(line_no, message))

    # --- statements -----------------------------------------------------------------

    def statement(self, text: str, line_no: int) -> None:
        word = text.split(None, 1)[0]
        if word == "end":
            if not self.open_areas:
                raise _Syntax("'end' without subgraph")
            self.open_areas.pop()
            return
        if word == "subgraph":
            self.subgraph(text, line_no)
            return
        if word == "direction":
            self.warn(line_no, "direction inside a subgraph is ignored (the layout uses one direction)")
            return
        if word == "class":
            self.class_statement(text, line_no)
            return
        if word in IGNORED:
            hint = "; use :::tone with one of " + "/".join(TONES) if word == "classDef" else ""
            self.warn(line_no, f"{word} is not supported and was ignored{hint}")
            return
        self.chain(text, line_no)

    def subgraph(self, text: str, line_no: int) -> None:
        rest = SUBGRAPH_RE.match(text).group("rest").strip()
        ident = ID_RE.match(rest)
        title = None
        if ident and ident.end() == len(rest):
            area_id = title = rest
        elif ident and rest[ident.end():].lstrip().startswith("["):
            area_id = ident.group(0)
            inner = rest[ident.end():].strip()
            if not inner.endswith("]"):
                raise _Syntax("subgraph title must be closed with ]")
            title = _unquote(inner[1:-1].strip())
        else:
            title = _unquote(rest)
            area_id = re.sub(r"\W+", "_", title.strip().lower()).strip("_") or "area"
            self.warn(line_no, f"subgraph without id; using {area_id!r} (write subgraph id[Title])")
        if area_id in self.graph.areas or area_id in self.graph.nodes:
            raise _Syntax(f"id {area_id!r} already used")
        area = Area(id=area_id, title=_plain(title), parent=self.area, line_no=line_no)
        if area.parent is not None:
            self.graph.areas[area.parent].children.append(area_id)
        self.graph.areas[area_id] = area
        self.open_areas.append(area)

    def class_statement(self, text: str, line_no: int) -> None:
        parts = text.split()
        if len(parts) != 3:
            raise _Syntax("use: class id1,id2 tone")
        for node_id in parts[1].split(","):
            self.set_tone(self.node(node_id, line_no), parts[2], line_no)

    def set_tone(self, node: Node, tone: str, line_no: int) -> None:
        if tone not in TONES:
            self.warn(line_no, f"class {tone!r} ignored; tones are " + "/".join(TONES))
            return
        node.tone = tone

    # --- chains of nodes and links ------------------------------------------------------

    def chain(self, text: str, line_no: int) -> None:
        pos = 0
        groups: list[list[str]] = []
        links: list[tuple[str, str, bool]] = []
        while True:
            group, pos = self.group(text, pos, line_no)
            groups.append(group)
            pos = _skip_ws(text, pos)
            if pos >= len(text):
                break
            link, pos = _link(text, pos)
            if link is None:
                raise _Syntax(f"unexpected text at {text[pos:pos + 12]!r}")
            links.append(link)
        for (label, style, arrow), sources, targets in zip(links, groups, groups[1:]):
            for source in sources:
                for target in targets:
                    self.graph.edges.append(Edge(source, target, label, style, arrow, line_no))

    def group(self, text: str, pos: int, line_no: int) -> tuple[list[str], int]:
        ids: list[str] = []
        while True:
            pos = _skip_ws(text, pos)
            node_id, pos = self.node_ref(text, pos, line_no)
            ids.append(node_id)
            after = _skip_ws(text, pos)
            if text.startswith("&", after):
                pos = after + 1
                continue
            return ids, pos

    def node_ref(self, text: str, pos: int, line_no: int) -> tuple[str, int]:
        match = ID_RE.match(text, pos)
        if not match:
            raise _Syntax(f"expected a node id at {text[pos:pos + 12]!r}")
        node_id = match.group(0)
        pos = match.end()
        if node_id in self.graph.areas:
            return node_id, pos
        node = self.node(node_id, line_no)

        for opener, closer, shape in SHAPES:
            if text.startswith(opener, pos):
                label, pos = _label(text, pos + len(opener), closer)
                node.shape = shape
                _apply_label(node, label)
                break
        if text.startswith("@{", pos):
            end = _closing_brace(text, pos + 1)
            self.metadata(node, text[pos + 1:end + 1], line_no)
            pos = end + 1
        if text.startswith(":::", pos):
            cls = ID_RE.match(text, pos + 3)
            if not cls:
                raise _Syntax("expected a class after :::")
            self.set_tone(node, cls.group(0), line_no)
            pos = cls.end()
        return node_id, pos

    def node(self, node_id: str, line_no: int) -> Node:
        if node_id in self.graph.areas:
            raise _Syntax(f"{node_id!r} is a subgraph, not a node")
        node = self.graph.nodes.get(node_id)
        if node is None:
            node = Node(id=node_id, title=node_id, line_no=line_no)
            self.graph.nodes[node_id] = node
        if node.parent is None and self.area is not None:
            node.parent = self.area
            self.graph.areas[self.area].nodes.append(node_id)
        return node

    def metadata(self, node: Node, body: str, line_no: int) -> None:
        try:
            data = yaml.safe_load(body)
        except yaml.YAMLError as exc:
            raise _Syntax(f"invalid @{{...}}: {exc.__class__.__name__}") from exc
        if not isinstance(data, dict):
            raise _Syntax("@{...} must be a mapping")
        for key, value in data.items():
            if key not in META_KEYS:
                self.warn(line_no, f"{node.id}: unknown key {key!r} ignored")
                continue
            value = "" if value is None else str(value)
            if key in ("img", "image"):
                node.image = value
            elif key == "eyebrow":
                node.eyebrow = value
            elif key == "badge":
                node.badge = value
            elif key == "label":
                _apply_label(node, value)


def _skip_ws(text: str, pos: int) -> int:
    while pos < len(text) and text[pos].isspace():
        pos += 1
    return pos


def _link(text: str, pos: int) -> tuple[tuple[str, str, bool] | None, int]:
    match = LINK_TEXT_RE.match(text, pos)
    if match:
        close = match.group("close")
        return (_plain(_unquote(match.group("text"))), _style(match.group("open") + close),
                close.endswith(">")), match.end()
    match = LINK_RE.match(text, pos)
    if not match:
        return None, pos
    pos = match.end()
    label = ""
    pipe = PIPE_LABEL_RE.match(text, pos)
    if pipe:
        label = _plain(_unquote(pipe.group("label").strip()))
        pos = pipe.end()
    return (label, _style(match.group("body")), match.group("right") == ">"), pos


def _style(body: str) -> str:
    if "." in body:
        return "dotted"
    if "=" in body:
        return "thick"
    return "solid"


def _label(text: str, pos: int, closer: str) -> tuple[str, int]:
    if text.startswith('"', pos):
        end = text.find('"', pos + 1)
        if end < 0:
            raise _Syntax("unclosed quote")
        label = text[pos + 1:end]
        after = end + 1
        if not text.startswith(closer, after):
            raise _Syntax(f"expected {closer!r} after the label")
        return label, after + len(closer)
    end = text.find(closer, pos)
    if end < 0:
        raise _Syntax(f"expected {closer!r}")
    return text[pos:end], end + len(closer)


def _closing_brace(text: str, pos: int) -> int:
    depth, quoted = 0, False
    for index in range(pos, len(text)):
        char = text[index]
        if char == '"':
            quoted = not quoted
        elif not quoted and char == "{":
            depth += 1
        elif not quoted and char == "}":
            depth -= 1
            if depth == 0:
                return index
    raise _Syntax("unclosed @{")


def _unquote(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] == '"':
        text = text[1:-1]
    return text


def _plain(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] == "`":
        text = text[1:-1]
    return " ".join(BR_RE.sub(" ", text).split())


def _apply_label(node: Node, label: str) -> None:
    text = label.strip()
    if len(text) >= 2 and text[0] == text[-1] == "`":
        text = text[1:-1]
    text = BR_RE.sub("\n", text)
    lines = [line.strip() for line in text.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    if not lines:
        return
    title = lines[0]
    if len(title) > 4 and title.startswith("**") and title.endswith("**"):
        title = title[2:-2]
    node.title = title
    node.description = "\n".join(lines[1:]).strip()
