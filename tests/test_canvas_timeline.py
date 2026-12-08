import pytest

from tts_md.models import VideoConfig
from tts_md.visual.canvas.diagram import Anchor, Diagram, Element
from tts_md.visual.canvas.timeline import build_canvas_timeline
from tts_md.visual.canvas.track import build_track, track_elements
from tts_md.visual.canvas.world import World
from tts_md.visual.cues import extract_cues

SIZE = (1920, 1080)


def make_world(cues=()):
    diagram = Diagram(width=6000, height=2000)
    for ident, path, kind, box in [
        ("front", "front", "area", (0, 0, 1000, 800)),
        ("web", "front/web", "card", (100, 100, 360, 120)),
        ("back", "back", "area", (4000, 0, 2000, 2000)),
        ("api", "back/api", "card", (4100, 100, 360, 140)),
        ("db", "back/db", "card", (4100, 1500, 360, 140)),
    ]:
        diagram.anchors[ident] = Anchor(ident, path, kind, box)
        diagram.elements.append(Element("", box, owner=ident, kind=kind))
    track = build_track(list(cues), (0, 2240), SIZE)
    elements, anchors = track_elements(track, "#fff", "#ddd")
    return World(
        diagram, SIZE,
        elements=diagram.elements + elements,
        anchors=list(diagram.anchors.values()) + anchors,
        track=track if track.frames else None,
    )


def build(text, spans, total=None, **cfg_canvas):
    extraction = extract_cues(text)
    cfg = VideoConfig()
    for key, value in cfg_canvas.items():
        setattr(cfg.canvas, key, value)
    world = make_world(extraction.cues)
    lines = extraction.markdown.splitlines()
    total = total if total is not None else max(end for _, end in spans.values())
    return build_canvas_timeline(extraction.cues, spans, lines, cfg, total, world), world


def test_starts_at_overview_and_arrives_at_anchor():
    # one spoken line of 10 s; the tag is at the end of the line -> anchor ~ 10 s
    tl, world = build("Agora o gateway !{@api}\n", {1: (0.0, 10.0)})
    assert tl.view_at(0) == world.overview()
    (move,) = tl.moves
    assert move.end == pytest.approx(10.0)
    assert 0.6 <= move.end - move.start <= 2.0
    assert tl.view_at(10.0).cx == pytest.approx(4100 + 180)


def test_explicit_travel_and_cut():
    tl, _ = build("a !{@api ~1.5s}\nb !{@web ~0}\n", {1: (0.0, 4.0), 2: (4.0, 8.0)})
    first, second = tl.moves
    assert first.end - first.start == pytest.approx(1.5)
    assert second.start == second.end  # cut
    assert second.start == pytest.approx(8.0 - VideoConfig().lead)  # cut lands with the lead


def test_squeeze_then_cut_when_tags_are_close():
    # anchors at 0.5*4=2.0, 2.4 and 2.5 s (three tags in one line)
    text = "xxxxxxxxxxxxxxxxxxxxxxxxx !{@api} xxxx !{@web} x !{@db} xxxxxxxxxxxxxxxxxxxxx\n"
    tl, _ = build(text, {1: (0.0, 4.0)})
    a, b, c = tl.moves
    assert b.start == pytest.approx(a.end)  # squeezed: starts when the previous ends
    assert c.start == c.end  # no room even for the squeeze: cut
    assert any("cut instead" in w.message for w in tl.warnings)


def test_clear_goes_back_to_overview_and_heading_does_nothing():
    text = "a !{@api}\n## Título\nb\nc !{clear}\n"
    tl, world = build(text, {1: (0, 3), 3: (3, 6), 4: (6, 9)})
    assert len(tl.moves) == 2
    assert tl.moves[-1].target == world.overview()


def test_unknown_target_warns_and_is_ignored():
    tl, _ = build("a !{@nope}\n", {1: (0, 3)})
    assert not tl.moves
    assert "no area or card" in tl.errors[0].message


def test_same_target_twice_does_not_move():
    tl, _ = build("a !{@api}\nb !{@api}\n", {1: (0, 3), 2: (3, 6)})
    assert len(tl.moves) == 1
    assert len(tl.plan) == 2


def test_pointer_relative_to_focus_and_warning_on_world():
    tl, _ = build("a !{@front} aqui !{120,40}\n", {1: (0, 6)})
    (pointer,) = tl.pointers
    assert (pointer.x, pointer.y) == (120, 40)
    tl, _ = build("aqui !{10,10}\n", {1: (0, 6)})
    assert any("whole world" in w.message for w in tl.warnings)


def test_pointer_with_area_ref_and_ends_on_move():
    tl, _ = build("a !{back:50%,50%} b\nc !{@web}\n", {1: (0, 4), 2: (4, 8)})
    (pointer,) = tl.pointers
    assert (pointer.x, pointer.y) == (5000, 1000)
    assert pointer.end == pytest.approx(tl.moves[0].start)


def test_highlight_duration_and_replacement():
    tl, _ = build("a !{*api|2s} b\nc !{*db}\n", {1: (0, 4), 2: (4, 8)})
    first, second = tl.highlights
    assert first.anchor.id == "api" and first.end - first.start <= 3.0
    assert second.anchor.id == "db" and second.end == 8


def test_images_jump_to_track_frames():
    text = "veja ![[a.png]] ![[b.png]] lado a lado\ndepois ![[c.png|~1s]]\n"
    tl, world = build(text, {1: (0, 4), 2: (4, 8)})
    assert [f.id for f in world.track.frames] == ["a", "c"]
    assert [f.refs for f in world.track.frames] == [("a.png", "b.png"), ("c.png",)]
    first, second = tl.moves
    assert first.start == first.end  # images cut by default, like a slide
    assert second.end - second.start == pytest.approx(1.0)
    assert tl.view_at(9).w == 1920  # a track frame fills the screen


def test_code_frame_and_line_marks():
    text = "```python\na = 1\nb = 2\n```\nolha a linha !{L2}\n"
    tl, world = build(text, {5: (0, 4)})
    assert [f.id for f in world.track.frames] == ["code1"]
    (mark,) = tl.code_marks
    assert mark.frame == "code1" and mark.highlight == (2, 2)


def test_line_pointer_without_code_on_screen():
    text = "```python\na = 1\n```\nfala\nvolta !{@api} e !{L1}\n"
    tl, _ = build(text, {4: (0, 3), 5: (3, 8)})
    assert not tl.code_marks
    assert any("line pointer" in w.message for w in tl.warnings)


def test_boundaries_cover_moves():
    tl, _ = build("a !{@api}\n", {1: (0.0, 10.0)})
    points = tl.boundaries()
    assert points[0] == 0 and points[-1] == 10
    assert tl.moves[0].start in points


def _inside_safe_area(view, box, aspect, margin):
    vx, vy, vw, vh = view.box(aspect)
    x, y, w, h = box
    eps = 1e-6
    return (
        x >= vx + vw * margin - eps and x + w <= vx + vw * (1 - margin) + eps
        and y >= vy + vh * margin - eps and y + h <= vy + vh * (1 - margin) + eps
    )


def test_point_on_card_edge_pans_card_into_safe_area():
    # centering on the card's corner would leave it half off screen
    tl, world = build("a !{@api:100%,100% x1}\n", {1: (0.0, 4.0)})
    view = tl.view_at(4.0)
    api = world.anchor("api").bbox
    assert _inside_safe_area(view, api, world.aspect, VideoConfig().canvas.safe_margin)
    plain = world.view_for(extract_cues("!{@api:100%,100% x1}").cues[0], world.world_anchor,
                           world.overview())[0]
    assert view.w == pytest.approx(plain.w)  # pans, never zooms


def test_safe_margin_zero_keeps_the_raw_view():
    tl, world = build("a !{@api:100%,100% x1}\n", {1: (0.0, 4.0)}, safe_margin=0.0)
    view = tl.view_at(4.0)
    api = world.anchor("api").bbox
    assert view.cx == pytest.approx(api[0] + api[2])


def test_zoomed_past_the_card_does_not_pan():
    # x4 on the card: it is bigger than the screen on purpose
    tl, world = build("a !{@api:100%,100% x4}\n", {1: (0.0, 4.0)})
    api = world.anchor("api").bbox
    assert tl.view_at(4.0).cx == pytest.approx(api[0] + api[2])


def test_highlight_off_screen_slides_camera_in():
    tl, world = build("a !{@web}\nb !{*api}\n", {1: (0.0, 4.0), 2: (4.0, 8.0)})
    assert len(tl.moves) == 2
    before, after = tl.moves[0].target, tl.view_at(8.0)
    assert after.w == pytest.approx(before.w)
    margin = VideoConfig().canvas.safe_margin
    assert _inside_safe_area(after, world.anchor("api").bbox, world.aspect, margin)
    assert tl.highlights[0].anchor.id == "api"


def test_highlight_already_on_screen_does_not_move():
    tl, _ = build("a !{@api}\nb !{*api}\n", {1: (0.0, 4.0), 2: (4.0, 8.0)})
    assert len(tl.moves) == 1
