"""The `flowchart` resolver: Mermaid subset -> Graphviz layout -> SVG cards, areas and edges."""

from __future__ import annotations

import json
import math
import shutil
import subprocess

from tts_md.visual.canvas.cards import CardLayout, draw_card, measure_card
from tts_md.visual.canvas.diagram import (
    Anchor,
    BBox,
    Diagram,
    Element,
    ResolveContext,
    esc,
    fmt,
)
from tts_md.visual.canvas.graph import Graph, GraphWarning
from tts_md.visual.canvas.mermaid import parse_flowchart
from tts_md.visual.canvas.theme import family, text_width

PT = 72.0  # Graphviz sizes are in inches; positions come back in points (= world units)
ARROW = 11.0
LABEL_PAD = 7.0


class GraphvizMissing(RuntimeError):
    pass


def require_dot() -> str:
    dot = shutil.which("dot")
    if dot is None:
        raise GraphvizMissing(
            "Graphviz 'dot' not found: the canvas mode needs it for the layout "
            "(Arch: pacman -S graphviz; Debian/Ubuntu: apt install graphviz)"
        )
    return dot


def resolve_flowchart(lines: list[str], first_line_no: int, ctx: ResolveContext) -> Diagram:
    graph = parse_flowchart(lines, first_line_no)
    warnings = list(graph.warnings)
    _check_edges(graph, warnings)

    cards: dict[str, CardLayout] = {}
    for node in graph.nodes.values():
        if node.image and node.image not in ctx.images:
            warnings.append(GraphWarning(node.line_no, f"{node.id}: image {node.image!r} not loaded"))
        layout = measure_card(node, ctx)
        if layout.lines > ctx.metrics.max_lines:
            warnings.append(GraphWarning(
                node.line_no,
                f"card {node.id!r} has {layout.lines} lines (> {ctx.metrics.max_lines}); "
                "it will be hard to read when framed: summarize it",
            ))
        cards[node.id] = layout

    data = _run_dot(_dot_source(graph, cards, ctx))
    diagram = _build(graph, cards, data, ctx)
    diagram.warnings = warnings + diagram.warnings
    return diagram


def _check_edges(graph: Graph, warnings: list[GraphWarning]) -> None:
    kept = []
    for edge in graph.edges:
        for end in (edge.source, edge.target):
            if end in graph.areas and not _descendant_nodes(graph, end):
                warnings.append(GraphWarning(edge.line_no, f"edge to empty subgraph {end!r} ignored"))
                break
        else:
            kept.append(edge)
    graph.edges = kept


def _descendant_nodes(graph: Graph, area_id: str) -> list[str]:
    area = graph.areas[area_id]
    found = list(area.nodes)
    for child in area.children:
        found.extend(_descendant_nodes(graph, child))
    return found


# --- Graphviz ---------------------------------------------------------------------------


def _q(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _dot_source(graph: Graph, cards: dict[str, CardLayout], ctx: ResolveContext) -> str:
    m, fonts = ctx.metrics, ctx.fonts
    bold = family(fonts.bold)
    out = [
        "digraph canvas {",
        f"  graph [compound=true rankdir={graph.direction} nodesep=0.55 ranksep=0.9 "
        f"splines=spline pad=0.4 fontname={_q(bold)}];",
        f"  edge [fontname={_q(family(fonts.sans))} fontsize={fmt(m.edge_label_size)}];",
        '  node [shape=box fixedsize=true label=""];',
    ]

    def node_line(node_id: str, indent: str) -> str:
        card = cards[node_id]
        return (f"{indent}{_q(node_id)} [width={card.width / PT:.4f} "
                f"height={card.height / PT:.4f}];")

    def area_block(area_id: str, indent: str) -> None:
        area = graph.areas[area_id]
        out.append(f"{indent}subgraph {_q('cluster_' + area_id)} {{")
        out.append(
            f"{indent}  label={_q(area.title)}; labeljust=l; labelloc=t; "
            f"fontsize={fmt(m.area_title_size)}; margin={fmt(m.area_pad)};"
        )
        for node_id in area.nodes:
            out.append(node_line(node_id, indent + "  "))
        for child in area.children:
            area_block(child, indent + "  ")
        out.append(f"{indent}}}")

    for root in graph.roots():
        area_block(root, "  ")
    for node_id in graph.free_nodes():
        out.append(node_line(node_id, "  "))

    for index, edge in enumerate(graph.edges):
        attrs = [f"id={_q(f'e{index}')}"]
        tail, head = edge.source, edge.target
        if tail in graph.areas:
            attrs.append(f"ltail={_q('cluster_' + tail)}")
            tail = _descendant_nodes(graph, tail)[0]
        if head in graph.areas:
            attrs.append(f"lhead={_q('cluster_' + head)}")
            head = _descendant_nodes(graph, head)[0]
        if edge.label:
            attrs.append(f"label={_q(edge.label)}")
        if not edge.arrow:
            attrs.append("arrowhead=none")
        out.append(f"  {_q(tail)} -> {_q(head)} [{' '.join(attrs)}];")
    out.append("}")
    return "\n".join(out)


def _run_dot(source: str) -> dict:
    dot = require_dot()
    result = subprocess.run(
        [dot, "-Tjson"], input=source, capture_output=True, text=True, timeout=60
    )
    if result.returncode != 0:
        raise RuntimeError(f"Graphviz failed to lay out the canvas: {result.stderr.strip()}")
    return json.loads(result.stdout)


# --- drawing ------------------------------------------------------------------------------


def _build(graph: Graph, cards: dict[str, CardLayout], data: dict, ctx: ResolveContext) -> Diagram:
    p, m, fonts = ctx.palette, ctx.metrics, ctx.fonts
    bb = [float(v) for v in data["bb"].split(",")]
    height = bb[3]
    diagram = Diagram(width=bb[2], height=bb[3])

    def flip(x: float, y: float) -> tuple[float, float]:
        return x, height - y

    objects = data.get("objects", [])
    areas: list[tuple[int, str, BBox]] = []
    for obj in objects:
        name = obj.get("name", "")
        if name.startswith("cluster_") and "bb" in obj:
            area_id = name[len("cluster_"):]
            x0, y0, x1, y1 = (float(v) for v in obj["bb"].split(","))
            box = (x0, height - y1, x1 - x0, y1 - y0)
            areas.append((_depth(graph, area_id), area_id, box))

    for depth, area_id, box in sorted(areas, key=lambda item: item[0]):
        area = graph.areas[area_id]
        x, y, w, h = box
        title_y = y + m.area_pad * 0.45
        svg = (
            f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}" rx="14" '
            f'fill="{p.area}" fill-opacity="0.75" stroke="{p.border}" stroke-width="1.5"/>'
            f'<text x="{fmt(x + m.area_pad * 0.75)}" y="{fmt(title_y + m.area_title_size)}" '
            f'font-family="{esc(family(fonts.bold))}" font-weight="700" '
            f'font-size="{fmt(m.area_title_size)}" fill="{p.text}">{esc(area.title)}</text>'
        )
        diagram.elements.append(Element(svg, box, owner=area_id, kind="area"))
        diagram.anchors[area_id] = Anchor(area_id, graph.path_of(area_id), "area", box)

    edge_elements: list[Element] = []
    for edge_data in data.get("edges", []):
        index = int(edge_data.get("id", "e-1")[1:])
        if index < 0 or index >= len(graph.edges):
            continue
        edge = graph.edges[index]
        points = _edge_points(edge_data, flip)
        if len(points) < 2:
            continue
        end = _edge_end(edge_data, flip) if edge.arrow else None
        svg, box = _edge_svg(points, end, edge.style, p.edge)
        key = (edge.source, edge.target)
        edge_elements.append(Element(svg, box, owner=f"{edge.source}->{edge.target}", kind="edge"))
        diagram.edges[key] = points + ([end] if end else [])
        if edge.label and "lp" in edge_data:
            lx, ly = flip(*(float(v) for v in edge_data["lp"].split(",")))
            label = _edge_label(edge.label, lx, ly, ctx)
            label.owner = f"{edge.source}->{edge.target}"
            edge_elements.append(label)
    diagram.elements.extend(edge_elements)

    for obj in objects:
        node_id = obj.get("name")
        if node_id not in graph.nodes or "pos" not in obj:
            continue
        cx, cy = flip(*(float(v) for v in obj["pos"].split(",")))
        card = cards[node_id]
        x, y = cx - card.width / 2, cy - card.height / 2
        box = (x, y, card.width, card.height)
        diagram.elements.append(
            Element(draw_card(graph.nodes[node_id], card, x, y, ctx), box, owner=node_id)
        )
        diagram.anchors[node_id] = Anchor(node_id, graph.path_of(node_id), "card", box)
    return diagram


def _depth(graph: Graph, area_id: str) -> int:
    depth, parent = 0, graph.areas[area_id].parent
    while parent is not None:
        depth, parent = depth + 1, graph.areas[parent].parent
    return depth


def _edge_points(edge_data: dict, flip) -> list[tuple[float, float]]:
    for op in edge_data.get("_draw_", []):
        if op.get("op") in ("b", "B"):
            return [flip(x, y) for x, y in op["points"]]
    return []


def _edge_end(edge_data: dict, flip) -> tuple[float, float] | None:
    for part in edge_data.get("pos", "").split():
        if part.startswith("e,"):
            _, x, y = part.split(",")
            return flip(float(x), float(y))
    return None


def _edge_svg(points, end, style: str, color: str) -> tuple[str, BBox]:
    d = f"M{fmt(points[0][0])},{fmt(points[0][1])}"
    rest = points[1:]
    for i in range(0, len(rest) - len(rest) % 3, 3):
        (x1, y1), (x2, y2), (x3, y3) = rest[i:i + 3]
        d += f" C{fmt(x1)},{fmt(y1)} {fmt(x2)},{fmt(y2)} {fmt(x3)},{fmt(y3)}"
    width = {"thick": 3.5, "dotted": 2.0}.get(style, 2.0)
    dash = ' stroke-dasharray="6 5"' if style == "dotted" else ""
    svg = (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{fmt(width)}"'
           f' stroke-linecap="round"{dash}/>')
    pts = list(points)
    if end is not None:
        last = points[-1]
        d += f" L{fmt(end[0])},{fmt(end[1])}"
        svg = (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{fmt(width)}"'
               f' stroke-linecap="round"{dash}/>')
        svg += _arrowhead(last, end, color)
        pts.append(end)
    xs = [pt[0] for pt in pts]
    ys = [pt[1] for pt in pts]
    box = (min(xs) - ARROW, min(ys) - ARROW, max(xs) - min(xs) + 2 * ARROW,
           max(ys) - min(ys) + 2 * ARROW)
    return svg, box


def _arrowhead(start, end, color: str) -> str:
    angle = math.atan2(end[1] - start[1], end[0] - start[0])
    left = angle + math.radians(152)
    right = angle - math.radians(152)
    tip = end
    a = (tip[0] + ARROW * math.cos(left), tip[1] + ARROW * math.sin(left))
    b = (tip[0] + ARROW * math.cos(right), tip[1] + ARROW * math.sin(right))
    return (f'<path d="M{fmt(tip[0])},{fmt(tip[1])} L{fmt(a[0])},{fmt(a[1])} '
            f'L{fmt(b[0])},{fmt(b[1])} Z" fill="{color}"/>')


def _edge_label(label: str, cx: float, cy: float, ctx: ResolveContext) -> Element:
    p, m, fonts = ctx.palette, ctx.metrics, ctx.fonts
    w = text_width(fonts.sans, m.edge_label_size, label) + 2 * LABEL_PAD
    h = m.edge_label_size + 10
    x, y = cx - w / 2, cy - h / 2
    svg = (
        f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}" rx="{fmt(h / 2)}" '
        f'fill="{p.surface}" stroke="{p.border}"/>'
        f'<text x="{fmt(cx)}" y="{fmt(cy + m.edge_label_size * 0.35)}" text-anchor="middle" '
        f'font-family="{esc(family(fonts.sans))}" font-size="{fmt(m.edge_label_size)}" '
        f'fill="{p.muted}">{esc(label)}</text>'
    )
    return Element(svg, (x, y, w, h), kind="label")
