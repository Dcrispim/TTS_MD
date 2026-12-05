import math

import pytest

from tts_md.visual.canvas.camera import Move, View, ease, fit, interpolate, natural_travel
from tts_md.visual.canvas.diagram import Anchor, Diagram, Element
from tts_md.visual.canvas.world import AddressError, World
from tts_md.visual.cues import CameraCue, Point

SIZE = (1920, 1080)


def make_world():
    diagram = Diagram(width=4000, height=2000)
    boxes = {
        "front": ("front", "area", (0, 0, 1000, 800)),
        "web": ("front/web", "card", (100, 100, 360, 120)),
        "back": ("back", "area", (2000, 0, 2000, 2000)),
        "api": ("back/api", "card", (2100, 100, 360, 140)),
        "auth": ("back/auth", "area", (2500, 500, 1000, 1000)),
        "login": ("back/auth/login", "card", (2600, 600, 360, 100)),
        "login2": ("front/x/login", "card", (100, 400, 360, 100)),
    }
    for ident, (path, kind, box) in boxes.items():
        diagram.anchors[ident] = Anchor(ident, path, kind, box)
        diagram.elements.append(Element("", box, owner=ident, kind=kind))
    return World(diagram, SIZE)


# --- camera math ----------------------------------------------------------------------


def test_fit_contains_box_with_aspect():
    view = fit((0, 0, 1000, 100), 16 / 9)
    x, y, w, h = view.box(16 / 9)
    assert x <= 0 and x + w >= 1000 and y <= 0 and y + h >= 100
    tall = fit((0, 0, 100, 1000), 16 / 9)
    assert tall.box(16 / 9)[3] >= 1000


def test_fit_respects_min_width():
    assert fit((0, 0, 10, 10), 16 / 9, min_width=960).w == 960


def test_interpolate_endpoints_and_zoom_out_in_the_middle():
    a, b = View(0, 0, 1000), View(10000, 0, 1000)
    path, length = interpolate(a, b)
    assert path(0) == pytest.approx(a) or math.isclose(path(0).cx, 0, abs_tol=1e-6)
    end = path(1)
    assert end.cx == pytest.approx(10000) and end.w == pytest.approx(1000)
    assert path(0.5).w > 1000 * 2  # flies out to travel far
    assert length > 0


def test_interpolate_pure_zoom():
    path, length = interpolate(View(5, 5, 1000), View(5, 5, 250))
    assert path(1).w == pytest.approx(250)
    assert length == pytest.approx(math.log(4) / math.sqrt(2))


def test_ease_bounds_and_symmetry():
    assert ease(0) == 0 and ease(1) == 1 and ease(0.5) == pytest.approx(0.5)
    assert ease(0.25) == pytest.approx(1 - ease(0.75))


def test_natural_travel_clamped():
    near = natural_travel(View(0, 0, 1000), View(10, 0, 1000), 0.6, 2.0)
    far = natural_travel(View(0, 0, 1000), View(10**7, 0, 1000), 0.6, 2.0)
    assert near == 0.6 and far == 2.0
    assert natural_travel(View(0, 0, 1000), View(0, 0, 1000), 0.6, 2.0) == 0.0


def test_move_at():
    move = Move(1.0, 2.0, View(0, 0, 1000), View(1000, 0, 1000))
    assert move.at(0.5) == move.source
    assert move.at(3.0) == move.target
    mid = move.at(1.5)
    assert 0 < mid.cx < 1000


def test_view_to_screen():
    view = View(960, 540, 1920)
    assert view.to_screen(960, 540, SIZE) == pytest.approx((960, 540))
    zoomed = View(960, 540, 960)
    assert zoomed.to_screen(960 + 100, 540, SIZE)[0] == pytest.approx(960 + 200)


# --- addressing -------------------------------------------------------------------------


def test_anchor_by_id_and_path():
    world = make_world()
    assert world.anchor("api").path == "back/api"
    assert world.anchor("back/auth").id == "auth"
    assert world.anchor("auth/login").id == "login"  # unique suffix
    assert world.anchor("all").kind == "world"


def test_anchor_errors():
    world = make_world()
    with pytest.raises(AddressError, match="did you mean"):
        world.anchor("apii")
    with pytest.raises(AddressError, match="no area or card at path"):
        world.anchor("front/nope")


def test_anchor_ambiguous_id():
    world = make_world()
    world.anchors.append(Anchor("api", "trilha/api", "frame", (0, 3000, 1920, 1080)))
    with pytest.raises(AddressError, match="ambiguous"):
        world.anchor("api")


def cam(targets=(), point=None, zoom=None):
    return CameraCue(line_no=1, col=0, targets=list(targets), point=point, zoom=zoom)


def test_view_for_card_uses_min_width():
    world = make_world()
    view, focus, _ = world.view_for(cam(["api"]), world.world_anchor, world.overview())
    assert focus.id == "api"
    assert view.w == pytest.approx(1920 / 2.0)
    assert view.cx == pytest.approx(2100 + 180)


def test_view_for_area_point_and_zoom():
    world = make_world()
    view, focus, _ = world.view_for(
        cam(["back"], Point(50, 50, True, True), 2), world.world_anchor, world.overview()
    )
    assert focus.id == "back"
    assert (view.cx, view.cy) == pytest.approx((3000, 1000))
    whole = world.view_for(cam(["back"]), world.world_anchor, world.overview())[0]
    assert view.w == pytest.approx(whole.w / 2)


def test_view_for_point_relative_to_focus():
    world = make_world()
    current = View(0, 0, 1234)
    focus = world.anchor("front")
    view, new_focus, warnings = world.view_for(cam(point=Point(100, 50)), focus, current)
    assert (view.cx, view.cy, view.w) == (100, 50, 1234)
    assert new_focus is focus and not warnings
    _, _, warnings = world.view_for(cam(point=Point(1, 1)), world.world_anchor, current)
    assert warnings


def test_view_for_group():
    world = make_world()
    view, focus, _ = world.view_for(cam(["web", "api"]), world.world_anchor, world.overview())
    x, y, w, h = view.box(world.aspect)
    assert x <= 100 and x + w >= 2460
    assert focus.kind == "group"
