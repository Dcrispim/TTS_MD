from tts_md.models import VideoConfig
from tts_md.visual import video
from tts_md.visual.cues import CanvasCue, extract_cues, downgrade_canvas
from tts_md.visual.timeline import build_timeline

DOC = """```canvas
flowchart LR
  a --> b
```
O app !{@a}, o gateway !{*b|2s} e a tela ![[x.png|5s ~1s]] e ![[y.png|~0]].
```python
!{@literal}
```
fala
"""


def test_downgrade_hides_scene_and_drops_canvas_tags():
    text = downgrade_canvas(DOC)
    assert text.startswith("```text !hide\nflowchart LR")
    assert "O app, o gateway e a tela ![[x.png|5s]] e ![[y.png]]." in text
    assert "!{@literal}" in text  # inside code: untouched
    result = extract_cues(text)
    assert not any(isinstance(c, CanvasCue) for c in result.cues)
    assert not result.warnings


def test_slide_timeline_ignores_canvas_cues():
    extraction = extract_cues(DOC)
    lines = extraction.markdown.splitlines()
    spans = {5: (0.0, 4.0), 9: (4.0, 6.0)}
    timeline = build_timeline(extraction.cues, spans, lines, VideoConfig(), 6.0)
    shown = {cue.ref for state in timeline.states for cue in state.images}
    assert shown == {"x.png", "y.png"}
    assert all(state.code is None or state.code.cue.lang == "python" for state in timeline.states)


def test_check_falls_back_when_canvas_unavailable(monkeypatch):
    import tts_md.visual.canvas as canvas

    monkeypatch.setattr(canvas, "unavailable_reason", lambda: "Graphviz 'dot' is not installed")
    enabled, warnings = video.check_canvas_document(extract_cues(DOC), VideoConfig(), {})
    assert not enabled
    assert "falling back to the slide mode" in warnings[0]


def test_two_canvas_fences_are_an_error():
    import pytest

    from tts_md.visual.canvas.world import canvas_cue

    doc = "```canvas\na\n```\n```canvas\nb\n```\n"
    with pytest.raises(ValueError, match="only one"):
        canvas_cue(extract_cues(doc))


def test_image_refs_include_card_images():
    doc = '```canvas\nlogin@{ img: "tela.png" }\n```\nveja ![[a.png]]\n'
    assert video.image_refs(extract_cues(doc)) == ["a.png", "tela.png"]
