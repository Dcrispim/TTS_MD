import shutil
import textwrap

import pytest

from tts_md.visual.canvas import get_resolver
from tts_md.visual.canvas.diagram import ResolveContext, intersects
from tts_md.visual.canvas.theme import Metrics, Palette, default_fonts

pytestmark = pytest.mark.skipif(shutil.which("dot") is None, reason="Graphviz not installed")

SCENE = textwrap.dedent(
    """
    flowchart LR
      subgraph front[Front-end]
        web["`**Web app**
        Chama a API com `fetch`.`"]
      end
      subgraph back[Back-end]
        api@{ eyebrow: "V2", badge: manual, label: "API" }
        subgraph dados[Dados]
          db[(Postgres)]
        end
      end
      web -->|HTTPS| api
      api --> db
      web --> dados
    """
).strip().splitlines()


@pytest.fixture(scope="module")
def diagram():
    ctx = ResolveContext(Palette(), Metrics(), default_fonts())
    return get_resolver("flowchart")(SCENE, 1, ctx)


def test_anchors_and_paths(diagram):
    assert not diagram.warnings, [w.message for w in diagram.warnings]
    paths = {a.id: a.path for a in diagram.anchors.values()}
    assert paths == {
        "front": "front", "back": "back", "dados": "back/dados",
        "web": "front/web", "api": "back/api", "db": "back/dados/db",
    }


def test_cards_inside_their_areas(diagram):
    def inside(inner, outer):
        x, y, w, h = inner
        ox, oy, ow, oh = outer
        return ox <= x and oy <= y and x + w <= ox + ow and y + h <= oy + oh

    a = diagram.anchors
    assert inside(a["web"].bbox, a["front"].bbox)
    assert inside(a["db"].bbox, a["dados"].bbox)
    assert inside(a["dados"].bbox, a["back"].bbox)
    assert not intersects(a["front"].bbox, a["back"].bbox)


def test_left_to_right(diagram):
    a = diagram.anchors
    assert a["web"].bbox[0] < a["api"].bbox[0] < a["db"].bbox[0]


def test_edges_and_elements(diagram):
    assert ("web", "api") in diagram.edges and ("web", "dados") in diagram.edges
    kinds = [e.kind for e in diagram.elements]
    assert kinds.count("card") == 3 and kinds.count("area") == 3 and "label" in kinds
    # areas first (drawn under), cards last (drawn on top)
    assert kinds.index("card") > max(i for i, k in enumerate(kinds) if k in ("area", "edge"))


def test_unknown_resolver():
    with pytest.raises(ValueError, match="unknown canvas resolver"):
        get_resolver("mindmap")
