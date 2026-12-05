import textwrap

from tts_md.visual.canvas.mermaid import parse_flowchart


def parse(text):
    return parse_flowchart(textwrap.dedent(text).strip("\n").splitlines(), first_line_no=10)


def messages(graph):
    return [w.message for w in graph.warnings]


def test_header_and_direction():
    assert parse("flowchart LR\na --> b").direction == "LR"
    assert parse("graph TD\na").direction == "TB"
    assert parse("a --> b").direction == "TB"


def test_full_example():
    graph = parse(
        """
        flowchart LR
          subgraph front[Front-end]
            web[Web app]
            mobile[App]
          end
          subgraph back[Back-end]
            api["`**API Gateway**
            Autentica e roteia`"]
            db[(Postgres)]
          end
          web -->|HTTPS| api
          mobile --> api
          api -->|SQL| db
        """
    )
    assert not graph.warnings, messages(graph)
    assert list(graph.areas) == ["front", "back"]
    assert graph.areas["front"].title == "Front-end"
    assert graph.areas["back"].nodes == ["api", "db"]
    api = graph.nodes["api"]
    assert (api.title, api.description, api.parent) == ("API Gateway", "Autentica e roteia", "back")
    assert graph.nodes["db"].shape == "cylinder"
    assert [(e.source, e.target, e.label) for e in graph.edges] == [
        ("web", "api", "HTTPS"),
        ("mobile", "api", ""),
        ("api", "db", "SQL"),
    ]
    assert graph.path_of("api") == "back/api"


def test_nested_areas_and_paths():
    graph = parse(
        """
        subgraph front[Front]
          subgraph auth[Auth]
            login
          end
        end
        """
    )
    assert graph.areas["auth"].parent == "front"
    assert graph.areas["front"].children == ["auth"]
    assert graph.path_of("login") == "front/auth/login"
    assert graph.roots() == ["front"]


def test_links_styles_chains_and_groups():
    graph = parse(
        """
        a -.-> b ==> c --- d
        a -- chama --> e
        x & y --> z
        """
    )
    edges = [(e.source, e.target, e.style, e.arrow, e.label) for e in graph.edges]
    assert edges == [
        ("a", "b", "dotted", True, ""),
        ("b", "c", "thick", True, ""),
        ("c", "d", "solid", False, ""),
        ("a", "e", "solid", True, "chama"),
        ("x", "z", "solid", True, ""),
        ("y", "z", "solid", True, ""),
    ]


def test_metadata_tone_and_class():
    graph = parse(
        """
        api@{ eyebrow: "V2 · PROD", badge: manual }
        login@{ img: "tela.png", label: "Login" }
        db:::danger
        class api warning
        q:::roxo
        """
    )
    api = graph.nodes["api"]
    assert (api.eyebrow, api.badge, api.tone) == ("V2 · PROD", "manual", "warning")
    assert graph.nodes["login"].image == "tela.png"
    assert graph.nodes["login"].title == "Login"
    assert graph.nodes["db"].tone == "danger"
    assert any("roxo" in m for m in messages(graph))


def test_badge_tone_inferred():
    graph = parse('a@{ badge: manual }\nb@{ badge: "automático" }\nc@{ badge: outro }')
    assert [graph.nodes[i].badge_tone for i in "abc"] == ["warning", "success", "neutral"]


def test_br_and_semicolons():
    graph = parse('a["Título<br>corpo"]; b --> a')
    assert graph.nodes["a"].title == "Título"
    assert graph.nodes["a"].description == "corpo"
    assert len(graph.edges) == 1


def test_node_moved_into_subgraph_when_listed_later():
    graph = parse("a --> b\nsubgraph s[S]\n  b\nend")
    assert graph.nodes["b"].parent == "s"
    assert graph.nodes["a"].parent is None


def test_warnings_with_line_numbers():
    graph = parse(
        """
        flowchart LR
        style a fill:#f00
        a --> ??
        subgraph s[S]
        """
    )
    lines = {w.line_no: w.message for w in graph.warnings}
    assert "style is not supported" in lines[11]
    assert "expected a node id" in lines[12]
    assert "without 'end'" in lines[13]


def test_edge_to_subgraph():
    graph = parse("subgraph back[Back]\n  api\nend\nweb --> back")
    assert [(e.source, e.target) for e in graph.edges] == [("web", "back")]
    assert "back" not in graph.nodes
