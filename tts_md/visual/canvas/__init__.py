"""Canvas mode: a fixed world built from the ```canvas fence, navigated by a camera."""

from __future__ import annotations

from tts_md.visual.canvas.diagram import Diagram, ResolveContext, Resolver
from tts_md.visual.canvas.flowchart import GraphvizMissing, require_dot, resolve_flowchart

RESOLVERS: dict[str, Resolver] = {"flowchart": resolve_flowchart}


def unavailable_reason() -> str | None:
    """Why the canvas mode cannot run here (None when it can)."""
    import shutil

    try:
        import resvg_py  # noqa: F401
    except ImportError:
        return "resvg-py is not installed (pip install 'tts-md[video]')"
    if shutil.which("dot") is None:
        return "Graphviz 'dot' is not installed"
    if shutil.which("fc-match") is None:
        return "fontconfig 'fc-match' is not installed"
    return None


def scene_image_refs(lines: list[str], resolver: str) -> list[str]:
    """Images referenced by the scene (card images), to resolve/upload like ![[...]]."""
    if resolver != "flowchart":
        return []
    from tts_md.visual.canvas.mermaid import parse_flowchart

    graph = parse_flowchart(lines)
    return [n.image for n in graph.nodes.values() if n.image]


def get_resolver(name: str) -> Resolver:
    try:
        return RESOLVERS[name]
    except KeyError:
        raise ValueError(
            f"unknown canvas resolver {name!r} (available: {', '.join(sorted(RESOLVERS))})"
        ) from None


__all__ = [
    "RESOLVERS",
    "Diagram",
    "GraphvizMissing",
    "ResolveContext",
    "Resolver",
    "get_resolver",
    "require_dot",
    "scene_image_refs",
    "unavailable_reason",
]
