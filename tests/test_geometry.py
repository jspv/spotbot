import shutil
from pathlib import Path

import pytest

from spotbot.calibration.poses import _NEIGHBOURS, interpolate, targets
from spotbot.collision import MARGIN, leg_gap, smallest_gap
from spotbot.geometry import (
    foot_spot,
    joint_angles,
    leg_angles,
    leg_points,
    to_degrees,
    to_us,
)
from spotbot.points import PointFile

DATA = Path(__file__).parent / "data"


@pytest.fixture
def points(tmp_path):
    return PointFile(shutil.copy(DATA / "pose_config_2027-01-01.yml", tmp_path))


def test_straight_leg_has_its_foot_ahead_of_the_hip():
    _, casing, pivot, foot = leg_points(90, 180)
    assert casing == pytest.approx((0, -107))
    assert pivot == pytest.approx((30, -107))
    assert foot == pytest.approx((30, -225.5))


def test_folded_leg_lies_under_its_casing():
    _, casing, pivot, foot = leg_points(0, 0)
    assert casing == pytest.approx((-107, 0))
    assert pivot == pytest.approx((-107, -30))
    assert foot == pytest.approx((11.5, -30))


@pytest.mark.parametrize("upper", range(0, 136, 15))
@pytest.mark.parametrize("knee", [5, 45, 90, 135, 160])
def test_angles_undo_points(upper, knee):
    assert leg_angles(*leg_points(upper, knee)[3]) == pytest.approx((upper, knee))


@pytest.mark.parametrize("spot", [(0, -230), (0, -5), (0, 0)])
def test_refuses_what_a_foot_cannot_reach(spot):
    with pytest.raises(ValueError, match="can't reach"):
        leg_angles(*spot)


@pytest.mark.parametrize("letter, name, degrees", [
    ("A", "square", 90), ("G", "straight", 180), ("E", "level", 0), ("K", "down", 90), ("C", "out", 120)])
def test_measured_points_are_at_their_angles(points, letter, name, degrees):
    us = points.get(letter, name).us
    assert to_us(letter, degrees, points) == pytest.approx(us)
    assert to_degrees(letter, us, points) == pytest.approx(degrees)


def test_every_calibration_route_is_clear(points):
    """The robot has done all of these without its legs touching."""
    for start, ends in _NEIGHBOURS.items():
        for end in ends:
            a, b = targets(start, points), targets(end, points)
            for step in range(51):
                assert smallest_gap(interpolate(a, b, step / 50), points) > MARGIN, (start, end, step)


def test_rear_shins_forward_come_close_to_straight_front_legs():
    """Worked out from the drawings before: within about 2 cm."""
    assert leg_gap((90, 180), (90, 90)) < 20


def test_crossed_legs_overlap():
    assert leg_gap((45, 90), (135, 170)) < 0


@pytest.mark.parametrize("shoulder", [75, 90, 105, 120])
@pytest.mark.parametrize("upper, knee", [(0, 10), (43, 96), (60, 161)])
def test_shoulder_angles_undo_foot_spots(shoulder, upper, knee):
    assert joint_angles(*foot_spot(shoulder, upper, knee)) == pytest.approx((shoulder, upper, knee))


def test_a_larger_shoulder_angle_swings_the_foot_outwards():
    assert foot_spot(90, 43, 96)[1] == pytest.approx(60.5)
    assert foot_spot(100, 43, 96)[1] > 90
