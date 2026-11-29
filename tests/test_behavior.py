import random

import pytest

from pet.behavior import REACT_DURATION, Pet, PressTracker, State
from pet.physics import Bounds

BOUNDS = Bounds(left=50, right=950, floor=1040, top=200)
DT = 1 / 60


def make_pet(seed=1, **kw):
    return Pet(BOUNDS, rng=random.Random(seed), **kw)


def run(pet, seconds, dt=DT):
    for _ in range(int(seconds / dt)):
        pet.update(dt)


@pytest.mark.parametrize("state", [State.WALK, State.RUN])
def test_walk_run_bounce_between_edges(state):
    pet = make_pet(x=100)
    pet._set_state(state)
    pet.state_duration = 1e9
    facings = set()
    for _ in range(int(30 / DT)):
        pet.update(DT)
        assert BOUNDS.left <= pet.body.x <= BOUNDS.right
        assert pet.body.y == BOUNDS.floor
        facings.add(pet.facing)
    assert facings == {-1, 1}


def test_jump_from_floor_rises_then_lands():
    pet = make_pet()
    pet.state_duration = 1e9
    assert pet.jump()
    pet.update(DT)
    assert pet.body.y < BOUNDS.floor
    assert pet.state == State.JUMP
    seen_fall = False
    for _ in range(int(3 / DT)):
        pet.update(DT)
        seen_fall |= pet.state == State.FALL
        if pet.state == State.IDLE:
            break
    assert seen_fall
    assert pet.state == State.IDLE
    assert pet.body.y == BOUNDS.floor
    assert pet.body.vy == 0


def test_drop_from_height_falls_to_idle():
    pet = make_pet()
    pet.start_drag()
    pet.drag_to(400, 500)
    pet.end_drag()
    assert pet.state == State.FALL
    for _ in range(int(3 / DT)):
        pet.update(DT)
        if pet.state != State.FALL:
            break
    assert pet.state == State.IDLE
    assert pet.body.y == BOUNDS.floor
    assert pet.body.vy == 0


def test_drop_at_floor_goes_idle_immediately():
    pet = make_pet()
    pet.start_drag()
    pet.drag_to(400, 2000)  # dưới sàn -> bị clamp về sàn
    assert pet.body.y == BOUNDS.floor
    pet.end_drag()
    assert pet.state == State.IDLE


def test_drag_clamps_to_bounds():
    pet = make_pet()
    pet.start_drag()
    pet.drag_to(-5000, -5000)
    assert pet.body.x == BOUNDS.left
    assert pet.body.y == BOUNDS.top


def test_no_auto_transition_while_dragging_or_airborne():
    for seed in range(20):
        pet = make_pet(seed)
        pet.start_drag()
        pet.drag_to(300, 600)
        run(pet, 30)
        assert pet.state == State.DRAG
        pet.end_drag()
        states = set()
        while pet.state != State.IDLE:
            pet.update(DT)
            states.add(pet.state)
        assert states <= {State.FALL, State.IDLE}


def test_auto_behaviour_visits_states_and_stays_valid():
    pet = make_pet(7)
    seen = set()
    for _ in range(int(600 / DT)):
        pet.update(DT)
        seen.add(pet.state)
        assert BOUNDS.left <= pet.body.x <= BOUNDS.right
        assert BOUNDS.top <= pet.body.y <= BOUNDS.floor
        if pet.state not in (State.JUMP, State.FALL):
            assert pet.body.y == BOUNDS.floor
    assert {State.IDLE, State.WALK, State.RUN, State.SLEEP, State.JUMP, State.FALL} <= seen


def test_react_finishes_after_duration():
    pet = make_pet()
    assert pet.click()
    assert pet.state == State.REACT
    run(pet, REACT_DURATION - 0.1)
    assert pet.state == State.REACT
    run(pet, 0.2)
    assert pet.state == State.IDLE


def test_click_wakes_sleeping_pet():
    pet = make_pet()
    pet.toggle_sleep()
    assert pet.state == State.SLEEP
    assert pet.click()
    assert pet.state == State.REACT


def test_click_in_air_keeps_physics():
    pet = make_pet()
    pet.jump()
    pet.update(DT)
    vy = pet.body.vy
    assert not pet.click()
    assert pet.state == State.JUMP
    assert pet.body.vy == vy


def test_pause_in_air_puts_pet_on_floor_and_freezes():
    pet = make_pet()
    pet.jump()
    pet.update(DT)
    pet.set_paused(True)
    assert pet.state == State.IDLE
    assert pet.body.y == BOUNDS.floor
    x = pet.body.x
    run(pet, 10)
    assert pet.state == State.IDLE and pet.body.x == x
    pet.set_paused(False)
    run(pet, 10)
    assert pet.state_serial > 0


def test_hold_freezes_ground_behaviour():
    pet = make_pet()
    pet.hold = True
    run(pet, 20)
    assert pet.state == State.IDLE


def test_set_bounds_keeps_feet_on_new_floor():
    pet = make_pet(x=900)
    new = Bounds(left=0, right=600, floor=700, top=100)
    pet.set_bounds(new)
    assert pet.body.x == 600
    assert pet.body.y == 700
    assert pet.state == State.IDLE


def test_huge_dt_is_capped():
    pet = make_pet()
    pet.jump()
    pet.update(1000.0)  # ví dụ máy vừa resume từ sleep
    assert BOUNDS.top <= pet.body.y <= BOUNDS.floor


def test_speed_multiplier_scales_walk():
    slow, fast = make_pet(x=100), make_pet(x=100)
    fast.speed_multiplier = 2.0
    for p in (slow, fast):
        p.facing = 1
        p._set_state(State.WALK)
        p.state_duration = 1e9
        run(p, 1)
    assert fast.body.x - 100 == pytest.approx(2 * (slow.body.x - 100), rel=0.05)


LEFT_SCREEN = Bounds(left=40, right=1496, floor=816, top=60)
RIGHT_SCREEN = Bounds(left=1960, right=3800, floor=1032, top=60)


def two_screen_pet(start: Bounds, x: float, facing: int, state=State.WALK):
    pet = Pet(start, x=x, rng=random.Random(3))
    screens = {"current": start}
    crossings = []

    def neighbor(direction):
        cur = screens["current"]
        if cur is LEFT_SCREEN and direction > 0:
            return RIGHT_SCREEN
        if cur is RIGHT_SCREEN and direction < 0:
            return LEFT_SCREEN
        return None

    def on_cross(direction):
        screens["current"] = neighbor(direction)
        crossings.append(direction)

    pet.neighbor = neighbor
    pet.on_cross = on_cross
    pet.facing = facing
    pet._set_state(state)
    pet.state_duration = 1e9
    return pet, crossings


@pytest.mark.parametrize("state", [State.WALK, State.RUN])
def test_walks_across_to_right_screen_and_lands(state):
    pet, crossings = two_screen_pet(LEFT_SCREEN, 1400, 1, state)
    for _ in range(int(5 / DT)):
        pet.update(DT)
        if crossings and pet.state not in (State.JUMP, State.FALL):
            break
    assert crossings == [1]
    assert pet.bounds is RIGHT_SCREEN
    assert pet.body.y == RIGHT_SCREEN.floor
    assert RIGHT_SCREEN.left <= pet.body.x <= RIGHT_SCREEN.right
    assert pet.facing == 1


def test_walks_back_to_left_screen():
    pet, crossings = two_screen_pet(RIGHT_SCREEN, 2050, -1)
    for _ in range(int(5 / DT)):
        pet.update(DT)
        if crossings and pet.state not in (State.JUMP, State.FALL):
            break
    assert crossings == [-1]
    assert pet.bounds is LEFT_SCREEN
    assert pet.body.y == LEFT_SCREEN.floor
    assert pet.facing == -1


def test_cross_happens_at_apex_and_keeps_height():
    pet, crossings = two_screen_pet(LEFT_SCREEN, LEFT_SCREEN.right - 1, 1)
    for _ in range(int(3 / DT)):
        height_before = LEFT_SCREEN.floor - pet.body.y
        pet.update(DT)
        if crossings:
            break
        if pet.state == State.JUMP:
            # Khi còn đang bay lên thì vẫn ở màn cũ, sát mép.
            assert pet.body.x == LEFT_SCREEN.right
    assert crossings == [1]
    assert pet.body.vy >= 0
    assert height_before > 30
    assert pet.bounds.floor - pet.body.y == pytest.approx(height_before, abs=5)


def test_no_neighbor_still_bounces():
    pet, crossings = two_screen_pet(RIGHT_SCREEN, RIGHT_SCREEN.right - 50, 1)
    run(pet, 3)
    assert crossings == []
    assert pet.facing == -1
    assert pet.bounds is RIGHT_SCREEN


class TestPressTracker:
    def test_small_move_is_click(self):
        t = PressTracker(10)
        t.press(100, 100)
        assert not t.move(104, 103)
        assert t.release() == "click"

    def test_crossing_threshold_starts_drag_once(self):
        t = PressTracker(10)
        t.press(100, 100)
        assert t.move(106, 105)
        assert not t.move(150, 150)
        assert t.dragging
        assert t.release() == "drag_end"

    def test_release_without_press(self):
        assert PressTracker(10).release() is None

    def test_cancel_reports_drag(self):
        t = PressTracker(4)
        t.press(0, 0)
        t.move(10, 0)
        assert t.cancel() is True
        assert not t.pressed
