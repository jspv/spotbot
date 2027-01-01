"""Poses, predictions and the routes between poses."""
import shutil
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from spotbot.calibration.joints import ANGLES, JOINTS, US_PER_DEGREE, predict
from spotbot.calibration.poses import POSES, duration, interpolate, route, targets
from spotbot.points import PointFile

ROOT = Path(__file__).parent.parent.parent
SIGNS = {4: 1, 0: -1, 12: 1, 8: -1, 5: -1, 1: 1, 13: -1, 9: 1, 6: -1, 2: 1, 14: 1, 10: -1}
LEGS = ("ABC", "DEF", "GHI", "JKL")


@pytest.fixture
def points(tmp_path):
    return PointFile(shutil.copy(ROOT / "tests/data/pose_config_2026-12-31.yml", tmp_path / "p.yml"))


def angle(points, letter, us):
    """Nominal angle, worked back from the Resting position."""
    joint = JOINTS[letter]
    name = joint.point_names[0]
    return ANGLES[name] + (us - points.get(letter, name).us) / US_PER_DEGREE * joint.sign


def test_joints_match_the_robot():
    config = YAML().load((ROOT / "servo_config.yml").read_text())
    assert {letter: j.channel for letter, j in JOINTS.items()} == {
        letter: servo["channel"] for letter, servo in config.items()
    }
    assert {j.channel: j.sign for j in JOINTS.values()} == SIGNS
    kinds = {"Knee": "knee", "Upper": "upper", "Shoulder": "shoulder"}
    for letter, servo in config.items():
        leg, _, kind = servo["description"].rpartition("-")
        assert (JOINTS[letter].leg, JOINTS[letter].kind) == (leg.lower().replace("-", " "), kinds[kind])


@pytest.mark.parametrize("letter, name, us", [
    ("A", "square", 1184.4), ("G", "square", 1271.6), ("A", "straight", 1828.8),
    ("G", "straight", 627.2), ("B", "down", 1083.35), ("H", "down", 1473.15),
    ("C", "out", 1044.2), ("I", "out", 1552.55), ("A", "folded", 540),
])
def test_first_predictions(points, letter, name, us):
    assert predict(JOINTS[letter], points, name) == pytest.approx(us, abs=0.01)


def test_a_measured_point_beats_the_prediction(points):
    points.set("A", "square", 1190.25, "2027-01-02")
    assert predict(JOINTS["A"], points, "square") == 1190.25


def test_no_resting_position_means_no_prediction(points):
    points.set("A", "folded", None, None)
    with pytest.raises(ValueError, match="A"):
        predict(JOINTS["A"], points, "square")


def test_poses_use_the_designed_angles(points):
    def angles(pose, leg="ABC"):
        return [ANGLES[POSES[pose].point_name(JOINTS[letter])] for letter in leg]

    assert angles("resting") == [0, 0, 90]
    assert angles("shins_down") == [90, 0, 90]
    assert angles("tall") == [180, 90, 90]
    assert angles("wide") == [0, 0, 120]
    assert angles("fronts_down") == [0, 90, 90] and angles("fronts_down", "DEF") == [0, 0, 90]


def test_routes_only_use_neighbours():
    assert route("tall", "wide") == ["tall", "shins_down", "resting", "wide"]
    assert route("resting", "tall") == ["resting", "shins_down", "tall"]
    assert route("fronts_down", "wide") == ["fronts_down", "resting", "wide"]
    assert route("wide", "wide") == ["wide"]


def samples(points, start, end):
    a, b = targets(start, points), targets(end, points)
    for percent in range(101):
        yield interpolate(a, b, percent / 100)


def test_shins_stay_vertical_between_shins_down_and_tall(points):
    for position in samples(points, "shins_down", "tall"):
        for knee, upper, _ in LEGS:
            shin = angle(points, upper, position[upper]) + 180 - angle(points, knee, position[knee])
            assert abs(shin - 90) <= 5


def test_no_route_has_upper_legs_down_with_knees_square(points):
    for start in POSES:
        for end in POSES:
            steps = route(start, end)
            for a, b in zip(steps, steps[1:]):
                for position in samples(points, a, b):
                    for knee, upper, _ in LEGS:
                        assert not (angle(points, upper, position[upper]) > 60
                                    and 60 < angle(points, knee, position[knee]) < 120)


def test_all_joints_arrive_together_at_15_degrees_per_second(points):
    a, b = targets("shins_down", points), targets("tall", points)
    assert interpolate(a, b, 1.0) == b and interpolate(a, b, 0.0) == a
    assert duration(a, b) == pytest.approx(6.0)  # 90 degrees
    assert duration(a, a) == 0
