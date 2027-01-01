"""Sitting and standing, run against the simulated Maestro with a pretend clock."""
import math
import shutil
from dataclasses import replace
from itertools import pairwise
from pathlib import Path as File

import pytest

from spotbot.bank import ServoBank
from spotbot.calibration.joints import JOINTS
from spotbot.calibration.poses import targets
from spotbot.calibration.session import IDLE_LIMIT, NotNow
from spotbot.file_utils import ServoConfiFile
from spotbot.geometry import HIPS, SHOULDERS, foot_spot, to_degrees
from spotbot.motion import (
    BODIES,
    FOOT_OUT,
    FOOT_X,
    LEGS,
    NEXT,
    SPEEDS,
    STANDING,
    TOUR,
    US_PER_SECOND,
    Body,
    BodySession,
    Glide,
    Path,
    ease,
    plan,
)
from spotbot.points import PointFile
from spotbot.simulation import SimulatedRelay, SimulatedServoController

ROOT = File(__file__).parent.parent
MOVES = [*NEXT.items(), ("sit", "resting"), *(("stand", name) for name in STANDING)]


@pytest.fixture
def points(tmp_path):
    return PointFile(shutil.copy(ROOT / "tests/data/pose_config_2027-01-01.yml", tmp_path / "pose.yml"))


@pytest.fixture
def bank(tmp_path, points):
    path = shutil.copy(ROOT / "tests/data/servo_config_2027-01-01.yml", tmp_path / "servo.yml")
    ctl = SimulatedServoController()
    return ServoBank(ServoConfiFile(str(path), ctl).servos, ctl, SimulatedRelay(), points)


class Rig:
    def __init__(self, bank):
        self.now, self.bank = 1000.0, bank
        self.port = bank.ctl._port
        self.port.clock = lambda: self.now
        self.session = BodySession(bank)

    def run(self, seconds, each=lambda: None):
        for _ in range(round(seconds / 0.05)):
            self.now += 0.05
            self.session.tick(self.now)
            each()

    def ready(self):
        for _ in range(1000):
            self.run(0.05)
            if self.session.ready:
                return self
        raise AssertionError(f"{self.session.phase}: {self.session.cut_reason}")

    def start(self):
        self.session.power_on(self.now)
        return self.ready()

    def go(self, place):
        while self.session.place != place:
            self.session.next()
            self.ready()
        return self

    def positions(self):
        return {k: self.port.positions[s.channel] / 4 for k, s in self.bank.servos.items()}


@pytest.fixture
def rig(bank):
    return Rig(bank)


def world_feet(body, positions, points):
    """Where each foot is on the floor, from the servo positions alone."""
    slope, feet = math.radians(body.pitch), {}
    letters = {(j.leg, j.kind): k for k, j in JOINTS.items()}
    for leg in LEGS:
        x, out, up = foot_spot(*(to_degrees(letters[leg, kind], positions[letters[leg, kind]], points)
                                 for kind in ("shoulder", "upper", "knee")))
        x += HIPS if leg.startswith("front") else 0
        y = (out + SHOULDERS / 2) * (1 if leg.endswith("left") else -1) + body.side
        z = up + 10
        feet[leg] = (x * math.cos(slope) - z * math.sin(slope) - body.back,
                     y, x * math.sin(slope) + z * math.cos(slope) + body.height)
    return feet


@pytest.mark.parametrize("start, end", MOVES)
def test_feet_stay_planted(points, start, end):
    glides = [part for part in Path(start, end, points).parts if isinstance(part, Glide)]
    assert glides
    for glide in glides:
        for i in range(21):
            for leg, foot in world_feet(glide.body(i / 20), glide.at(i / 20), points).items():
                x, y = FOOT_X + (HIPS if leg.startswith("front") else 0), FOOT_OUT * (1 if leg.endswith("left") else -1)
                up = glide.body(i / 20).lift if leg == glide.body(i / 20).lifted else 0
                assert foot == pytest.approx((x, y, up), abs=0.01)


def test_sit_has_straight_front_legs_and_folded_rear_ones(points):
    sit = BODIES["sit"].positions(points)
    for knee in "AG":
        assert to_degrees(knee, sit[knee], points) > 160
    for knee in "DJ":
        assert to_degrees(knee, sit[knee], points) < 45


def front_share(body):
    """How much of the weight is on the front legs, if it's midway between the hips."""
    return (math.cos(math.radians(body.pitch)) * HIPS / 2 - body.back - FOOT_X) / HIPS


def front_height(body):
    return body.height + HIPS * math.sin(math.radians(body.pitch))


def test_gets_up_from_a_sit_by_leaning_forward_then_raising_the_rear_first(points):
    lean, rise = Path("sit", "stand", points).parts
    assert front_height(lean.body(1)) < front_height(lean.body(0)) / 2
    assert lean.body(1).height - lean.body(0).height < 20  # the rear waits
    assert front_share(lean.body(0)) < 0.25 and front_share(lean.body(1)) > 0.5
    half = rise.body(0.5)
    assert all(front_share(rise.body(i / 20)) > 0.5 for i in range(16))
    assert half.height - lean.body(1).height > 50 > 2 * (front_height(half) - front_height(lean.body(1)))
    assert rise.body(1) == BODIES["stand"]


@pytest.mark.parametrize("weight_behind", [0, 15])
@pytest.mark.parametrize("start, name", [("stand", name) for name in STANDING])
def test_momentum_cannot_tip_it_at_any_speed(points, start, name, weight_behind):
    """It fell over backwards on the robot, leaning back quickly to lift a front foot.

    Works out from the movement itself where its weight seems to be, 50 times a second.
    """
    path = Path(start, name, points)
    for factor in SPEEDS.values():
        for part, seconds in zip(path.parts, path._lengths(factor)):
            steps = max(10, round(seconds / 0.02))
            bodies = [part.body(ease(i / steps)) for i in range(steps + 1)]
            bodies = [bodies[0], *bodies, bodies[-1]]
            for before, now, after in zip(bodies, bodies[1:], bodies[2:]):
                push = [(a - 2 * b + c) * (steps / seconds) ** 2 * (now.height + 20) / 9810
                        for a, b, c in zip(before.middle(), now.middle(), after.middle())]
                moved = replace(now, back=now.back + push[0] + weight_behind, side=now.side - push[1])
                assert moved.balance() > 10, (factor, now)


def test_leaves_most_room_behind_when_lifting_a_front_foot():
    for side in ("left", "right"):
        assert STANDING[f"lift front {side}"][1].middle()[0] - FOOT_X > 75


@pytest.mark.parametrize("start, end", MOVES)
def test_path_ends_and_speed(points, start, end):
    path = Path(start, end, points)
    end = path.end
    for place, positions in ((start, path.at(0)), (end, path.at(path.seconds()))):
        wanted = targets("resting", points) if place == "resting" else BODIES[place].positions(points)
        assert positions == pytest.approx(wanted)
    steps = [path.at(i * 0.05) for i in range(int(path.seconds() / 0.05) + 2)]
    fastest = max(abs(b[k] - a[k]) / 0.05 for a, b in pairwise(steps) for k in a)
    assert fastest <= US_PER_SECOND * 1.01


def test_live_files_allow_every_move(monkeypatch):
    monkeypatch.setattr("spotbot.motion.SAMPLES", 400)  # closer together than there is time for on the Pi
    servos = ServoConfiFile(str(ROOT / "servo_config.yml"), SimulatedServoController()).servos
    assert len(plan(servos, PointFile(ROOT / "pose_config.yml"))) == len(MOVES)


def test_refuses_a_path_past_a_limit(bank):
    bank.servos["A"].max_us = 1000
    with pytest.raises(NotNow, match="servo A would pass its limit"):
        BodySession(bank)


@pytest.mark.parametrize("body, problem", [
    (Body(50, pitch=25, back=25), "rear left knee"), (Body(170, back=80), "balance")])
def test_notices_a_bad_body_position(body, problem):
    assert any(problem in found for found in body.problems())


def test_notices_a_foot_about_to_hit_the_shoulder(bank, points):
    from spotbot.motion import joint_problems
    positions = targets("resting", points)
    positions["B"] = points.get("B", "forward_folded").us - 20
    assert any("servo B" in p and "shoulder" in p for p in joint_problems(positions, bank.servos, points))


def test_refuses_unmeasured_and_repaired_joints(bank, points):
    points.set("A", "square", None, None)
    points.set_repaired("K", True)
    with pytest.raises(NotNow, match="A, K"):
        BodySession(bank)


def test_goes_all_the_way_round_and_finishes(rig):
    rig.start()
    for place in ("sit", "stand", "resting"):
        rig.go(place)
        wanted = targets("resting", rig.bank.points) if place == "resting" else BODIES[place].positions(rig.bank.points)
        assert rig.positions() == pytest.approx(wanted, abs=0.3)
        assert rig.bank.relay.active
    rig.session.finish()
    rig.run(0.2)
    assert rig.session.cut_reason == "Finished"
    assert not rig.bank.relay.active and not any(rig.positions().values())


@pytest.mark.parametrize("speed", SPEEDS)
def test_servos_keep_up_with_the_path(rig, speed):
    rig.session.speed = speed
    rig.start()
    rig.session.next()
    behind = []
    rig.run(18 / SPEEDS[speed], lambda: behind.append(max(abs(rig.positions()[k] - us) for k, us in rig.session._commanded.items())))
    assert max(behind) < 15 * SPEEDS[speed]
    real, planned = rig.session.took
    assert real == pytest.approx(planned, abs=0.11)


def test_speed_changes_wait_for_the_next_move(rig):
    rig.start()
    rig.session.speed = 1
    rig.session.next()
    rig.run(1)
    rig.session.speed = 5
    rig.ready()
    slow = rig.session.took[1]
    rig.go("stand").go("resting").go("sit")
    assert rig.session.took[1] == pytest.approx(slow / 8)


def test_enter_during_a_move_is_refused_and_not_remembered(rig):
    rig.start()
    rig.session.next()
    rig.run(1)
    with pytest.raises(NotNow):
        rig.session.next()
    rig.ready()
    rig.run(5)
    assert rig.session.place == "sit"


@pytest.mark.parametrize("when", ["moving", "sit", "stand"])
def test_cut_is_immediate(rig, when):
    rig.start()
    if when == "moving":
        rig.session.next()
        rig.run(3)
    else:
        rig.go(when)
    rig.session.cut("Space was pressed")
    assert not rig.bank.relay.active
    rig.run(0.05)
    assert not any(rig.positions().values())


@pytest.mark.parametrize("moving", [False, True])
@pytest.mark.parametrize("place", ["sit", "stand"])
def test_finish_lies_down_before_cutting(rig, place, moving):
    rig.session.speed = 1
    rig.start()
    if moving:
        if place == "stand":
            rig.go("sit")
        rig.session.next()
        rig.run(1)
    else:
        rig.go(place)
    rig.session.finish()
    last = {}
    rig.run(40, lambda: rig.bank.relay.active and last.update(rig.positions()))
    assert rig.session.cut_reason == "Finished"
    assert last == pytest.approx(targets("resting", rig.bank.points), abs=3)


def test_finish_while_starting_stays_down(rig):
    rig.session.power_on(rig.now)
    rig.run(2)
    rig.session.finish()
    rig.run(10)
    assert rig.session.cut_reason == "Finished" and rig.session.place == "resting"


def test_lies_down_when_left_alone(rig):
    rig.start().go("stand")
    rig.session.key_pressed(rig.now)
    rig.run(IDLE_LIMIT - 1)
    assert rig.session.heading is None and rig.bank.relay.active
    rig.run(3)
    assert rig.session.heading == "resting" and rig.bank.relay.active
    rig.run(15)
    assert rig.session.cut_reason == "Finished"


def test_a_stall_does_not_make_the_joints_jump(rig):
    rig.start()
    rig.session.next()
    rig.run(2)
    before = dict(rig.session._commanded)
    rig.now += 5
    rig.session.tick(rig.now)
    assert max(abs(us - before[k]) for k, us in rig.session._commanded.items()) <= US_PER_SECOND * 2 * 0.06 + 0.5


@pytest.mark.parametrize("fault", ["silent", "reset", "stranger"])
@pytest.mark.parametrize("moving", [False, True])
def test_faults_cut_power(rig, fault, moving):
    rig.session.speed = 1
    rig.start().go("sit")
    if moving:
        rig.session.next()
        rig.run(1)
    if fault == "silent":
        rig.port.silent = True
    elif fault == "stranger":
        rig.port.positions[17] = 6000
    else:  # a dip in the supply: the Maestro forgets everything, but still answers
        for memory in (rig.port.positions, rig.port._targets, rig.port._speeds):
            memory[:] = [0] * 24
    rig.run(1.5)
    assert rig.session.phase == "cut" and not rig.bank.relay.active


@pytest.mark.parametrize("leg", LEGS)
def test_lifts_only_one_foot_and_leans_away_from_it_first(leg):
    leaning, lifted, lowered = STANDING[f"lift {leg}"]
    assert leaning == lowered and leaning.lift == 0
    assert (lifted.lift, lifted.lifted) == (30, leg)
    assert lifted.balance() > 45
    assert Body(190, lift=30, lifted=leg).balance() < 25  # it would be close to tipping without leaning


def test_body_to_the_left_leans_every_leg_to_the_left(points):
    straight, left = Body(190).positions(points), Body(190, side=35).positions(points)
    change = {k: to_degrees(k, left[k], points) - to_degrees(k, straight[k], points) for k in "CFIL"}
    assert change["C"] < -5 and change["F"] < -5  # the left legs end up more under the body
    assert change["I"] > 5 and change["L"] > 5


def test_standing_moves_come_back_to_standing(rig):
    rig.session.speed = 5
    rig.start()
    with pytest.raises(NotNow, match="standing"):
        rig.session.perform(TOUR)
    rig.go("stand")
    standing = rig.positions()
    for name in STANDING:
        rig.session.perform(name)
        assert rig.session.heading == name
        rig.ready()
        assert rig.session.place == "stand" and rig.positions() == standing


def test_finish_with_a_foot_up_puts_it_down_before_lying_down(rig):
    rig.start().go("stand")
    rig.session.perform("lift front left")
    rig.run(1)
    rig.session.finish()
    assert rig.session.heading == "lift front left"
    rig.run(30)
    assert rig.session.cut_reason == "Finished"
