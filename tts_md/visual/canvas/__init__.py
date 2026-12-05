"""Canvas mode: a fixed world built from the ```canvas fence, navigated by a camera."""

from __future__ import annotations

from tts_md.visual.canvas.diagram import Diagram, ResolveContext, Resolver
from tts_md.visual.canvas.flowchart import GraphvizMissing, require_dot, resolve_flowchart

RESOLVERS: dict[str, Resolver] = {"flowchart": resolve_flowchart}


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
]
