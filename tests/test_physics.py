import pytest

from pet.physics import Body, Bounds, Rect, SpriteExtent, compute_bounds, restore_x, step

BOUNDS = Bounds(left=50, right=950, floor=1040, top=200)


def test_compute_bounds_basic():
    b = compute_bounds(Rect(0, 0, 1920, 1040), SpriteExtent(half_width=30, height=60))
    assert b.left == 30
    assert b.right == 1890
    assert b.floor == 1040
    assert b.top == 60


def test_compute_bounds_negative_origin_second_monitor():
    # Màn hình phụ nằm bên trái màn hình chính.
    b = compute_bounds(Rect(-1280, -200, 1280, 984), SpriteExtent(30, 60), floor_offset=-4)
    assert b.left == -1250
    assert b.right == -30
    assert b.floor == 780
    assert b.top == -140


def test_compute_bounds_tiny_screen_collapses_to_center():
    b = compute_bounds(Rect(100, 0, 40, 300), SpriteExtent(30, 60))
    assert b.left == b.right == 120


def test_step_wall_clamps_and_reports():
    body = Body(x=940, y=1040, vx=100)
    r = step(body, 0.5, BOUNDS, 900, airborne=False)
    assert body.x == 950
    assert r.hit_wall == 1
    body.vx = -100
    body.x = 55
    r = step(body, 0.5, BOUNDS, 900, airborne=False)
    assert body.x == 50
    assert r.hit_wall == -1


def test_jump_velocity_not_reset_on_ground():
    body = Body(x=500, y=1040, vy=-380)
    r = step(body, 1 / 60, BOUNDS, 900, airborne=True)
    assert body.y < 1040
    assert body.vy < 0
    assert not r.landed


def test_landing_sets_floor_and_zero_velocity():
    body = Body(x=500, y=1000, vy=200)
    landed = False
    for _ in range(60):
        landed = step(body, 1 / 60, BOUNDS, 900, airborne=True).landed or landed
        if landed:
            break
    assert landed
    assert body.y == 1040
    assert body.vy == 0


@pytest.mark.parametrize(
    "saved,expected",
    [(None, None), (500.0, 500.0), (10.0, 50.0), (-5.0, None), (2000.0, None)],
)
def test_restore_x(saved, expected):
    work = Rect(0, 0, 1000, 1040)
    assert restore_x(saved, work, BOUNDS) == expected
