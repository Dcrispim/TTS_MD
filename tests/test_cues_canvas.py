import pytest

from tts_md.visual.cues import (
    CameraCue,
    CanvasCue,
    ClearCue,
    CodeCue,
    HighlightCue,
    ImageCue,
    LinePointerCue,
    PointerCue,
    extract_cues,
)


def cues_of(text):
    return extract_cues(text).cues


def one(text):
    result = extract_cues(text)
    assert not result.warnings, result.warnings
    assert len(result.cues) == 1, result.cues
    return result.cues[0]


# --- slide mode stays the same -------------------------------------------------


def test_legacy_tags_unchanged():
    cues = cues_of("Olha ![[a.png|5s]] aqui !{120,340} e !{b.png@10%,20} !{L3-4|2s} !{clear}\n")
    image, pointer, pointer_ref, lines, clear = cues
    assert isinstance(image, ImageCue) and image.ref == "a.png" and image.duration == 5
    assert image.travel is None
    assert isinstance(pointer, PointerCue) and (pointer.x, pointer.y, pointer.ref) == (120, 340, None)
    assert pointer_ref.ref == "b.png" and pointer_ref.x_percent and not pointer_ref.y_percent
    assert isinstance(lines, LinePointerCue) and (lines.start, lines.end, lines.duration) == (3, 4, 2)
    assert isinstance(clear, ClearCue)


def test_legacy_invalid_duration_still_warns():
    result = extract_cues("x ![[a.png|5]] y\n")
    assert not result.cues
    assert "invalid duration" in result.warnings[0].message


def test_code_fence_still_code_cue():
    cue = cues_of("```python\nprint(1)\n```\nfala\n")[0]
    assert isinstance(cue, CodeCue) and cue.lines == ["print(1)"]


# --- canvas fence -----------------------------------------------------------------


def test_canvas_fence_collects_scene_lines():
    text = "```canvas\nflowchart LR\n  a --> b\n```\nfala\n"
    result = extract_cues(text)
    (cue,) = result.cues
    assert isinstance(cue, CanvasCue)
    assert cue.resolver == "flowchart"
    assert cue.lines == ["flowchart LR", "  a --> b"]
    assert "a --> b" in result.markdown  # stays in the markdown: silent like code


def test_canvas_fence_named_resolver():
    cue = cues_of("```canvas mindmap\nroot\n```\n")[0]
    assert isinstance(cue, CanvasCue) and cue.resolver == "mindmap"


def test_tags_inside_canvas_fence_are_text():
    cue = cues_of("```canvas\na[\"!{@x}\"]\n```\n")[0]
    assert cue.lines == ['a["!{@x}"]']


# --- camera -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "tag, targets, point, zoom, travel",
    [
        ("@api", ["api"], None, None, None),
        ("@front/auth", ["front/auth"], None, None, None),
        ("@web,db", ["web", "db"], None, None, None),
        ("@all", ["all"], None, None, None),
        ("@api ~2s", ["api"], None, None, 2.0),
        ("@api ~0", ["api"], None, None, 0.0),
        ("@api ~800ms", ["api"], None, None, 0.8),
        ("@front:120,40", ["front"], (120, 40, False, False), None, None),
        ("@front:50%,25% x2", ["front"], (50, 25, True, True), 2.0, None),
        ("@1000,500 x2", [], (1000, 500, False, False), 2.0, None),
        ("@api x1.5 ~1s", ["api"], None, 1.5, 1.0),
    ],
)
def test_camera_tags(tag, targets, point, zoom, travel):
    cue = one(f"vai !{{{tag}}} lá\n")
    assert isinstance(cue, CameraCue)
    assert cue.targets == targets
    got = None if cue.point is None else (cue.point.x, cue.point.y, cue.point.x_percent, cue.point.y_percent)
    assert got == point
    assert cue.zoom == zoom
    assert cue.travel == travel


@pytest.mark.parametrize(
    "tag, message",
    [
        ("@", "empty camera target"),
        ("@api ~2", "invalid travel"),
        ("@api y2", "unknown camera option"),
        ("@all,api", "cannot be combined"),
        ("@a,b x2", "zoom needs a single target"),
        ("@front:abc", "invalid camera point"),
        ("@bad name!", "unknown camera option"),
    ],
)
def test_camera_invalid(tag, message):
    result = extract_cues(f"x !{{{tag}}} y\n")
    assert not result.cues
    assert message in result.warnings[0].message


def test_camera_tag_is_removed_from_speech():
    result = extract_cues("A requisição sai do app !{@web}, passa pelo gateway !{@api ~0}.\n")
    assert result.markdown == "A requisição sai do app, passa pelo gateway.\n"
    assert [c.targets for c in result.cues] == [["web"], ["api"]]


# --- highlight, pointer on areas, image travel ------------------------------------


def test_highlight():
    cue = one("este !{*api|3s} aqui\n")
    assert isinstance(cue, HighlightCue) and cue.target == "api" and cue.duration == 3


def test_highlight_path():
    cue = one("este !{*back/api} aqui\n")
    assert cue.target == "back/api" and cue.duration is None


def test_pointer_with_area_colon():
    cue = one("aqui !{front:120,40}\n")
    assert isinstance(cue, PointerCue) and cue.ref == "front" and (cue.x, cue.y) == (120, 40)


def test_pointer_with_card_at():
    cue = one("aqui !{api@50%,30%}\n")
    assert cue.ref == "api" and cue.x_percent and cue.y_percent


def test_image_travel_and_duration():
    cue = one("tela ![[login.png|~1s]] e\n")
    assert cue.travel == 1.0 and cue.duration is None
    cue = one("tela ![[login.png|5s ~0]] e\n")
    assert cue.duration == 5 and cue.travel == 0
