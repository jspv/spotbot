"""What gets saved, and how far a joint may move while calibrating."""
import pytest

from spotbot.calibration.joints import JOINTS
from spotbot.calibration.poses import POSES, targets
from spotbot.calibration.results import (allowed, apply_scale, apply_shift, folded_angle,
                                         refit_advice, snap, suggest_limits)

TODAY = "2027-01-02"
A, B, C, G, H, I = (JOINTS[letter] for letter in "ABCGHI")


def measure(points, **values):
    for key, us in values.items():
        letter, name = key.split("_")
        points.set(letter, name, us, TODAY)


def test_snap_changes_a_shared_point_once(points):
    reported = targets("shins_down", points) | {"B": 1720.25}
    snap(reported, POSES["shins_down"], points, TODAY)
    assert points.get("B", "level").us == 1720.25 and points.get("B", "level").measured == TODAY
    assert points.get("A", "square").us == reported["A"]
    assert targets("resting", points)["B"] == targets("wide", points)["B"] == 1720.25
    # joints that didn't change keep the day they were really measured
    assert points.get("E", "level").measured == "2026-12-31"


def test_snap_confirms_a_value_that_needed_checking(points):
    points.set("B", "level", 1727.75, "2026-12-31", check=True)
    snap(targets("resting", points), POSES["resting"], points, TODAY)
    assert points.get("B", "level").check is False


def test_allowance_past_a_saved_position_is_5_degrees(points, servos):
    low, high = allowed(A, servos["A"], points, "folded", repaired=False)
    assert low == pytest.approx(504.2)
    assert high == pytest.approx(540 + 20 * 7.16)  # opening is safe, but stay near the pose


def test_allowance_past_a_limit_is_5_degrees(points, servos):
    measure(points, A_straight=1830)
    servos["A"].max_us = 1757
    low, high = allowed(A, servos["A"], points, "straight", repaired=False)
    assert high == pytest.approx(1830 + 35.8) and low == pytest.approx(1830 - 143.2)


def test_allowance_when_repaired_is_20_degrees_within_the_absolute_range(points, servos):
    assert allowed(A, servos["A"], points, "folded", repaired=True) == (500, pytest.approx(683.2))
    low, high = allowed(G, servos["G"], points, "folded", repaired=True)
    assert (low, high) == (pytest.approx(1772.8), 2000)


def test_allowance_around_a_prediction_is_15_degrees(points, servos):
    low, high = allowed(A, servos["A"], points, "square", repaired=False)
    assert (low, high) == (pytest.approx(1077.0), pytest.approx(1291.8))


def test_repair_shift_moves_other_points_and_limits(points, servos):
    measure(points, A_folded=640, A_square=1184, A_straight=1829)
    apply_shift(A, servos["A"], points, "folded", 100.5)
    assert points.get("A", "folded").us == 640 and not points.get("A", "folded").check
    for name, us in (("square", 1284.5), ("straight", 1929.5)):
        assert points.get("A", name).us == us and points.get("A", name).check
    assert (servos["A"].min_us, servos["A"].max_us) == (641, 2000)  # safe side, absolute end
    assert not points.limit_checked("A", "low") and not points.limit_checked("A", "high")


def test_repair_shift_moves_the_folded_limit_too(points, servos):
    points.set("B", "forward_folded", 1004, TODAY)
    apply_shift(B, servos["B"], points, "level", 30)
    assert points.get("B", "forward_folded").us == 1034 and points.get("B", "forward_folded").check


def test_repair_shift_leaves_unmeasured_points_empty(points, servos):
    apply_shift(A, servos["A"], points, "folded", 50)
    assert points.get("A", "square").us is None


def test_scale_uses_the_points_checked_with_a_plumb_line(points, servos):
    measure(points, A_square=1184.25, A_straight=1828.75, B_down=1083.25)
    apply_scale(A, servos["A"], points)
    apply_scale(B, servos["B"], points)
    a, b = servos["A"], servos["B"]
    assert (a.angle1_us, a.angle1_deg, a.angle2_us, a.angle2_deg) == (1184.25, 90, 1828.75, 180)
    assert (b.angle1_us, b.angle1_deg, b.angle2_us, b.angle2_deg) == (1727.75, 0, 1083.25, 90)


def test_scale_is_left_alone_until_both_points_exist(points, servos):
    apply_scale(A, servos["A"], points)
    assert servos["A"].angle1_us == servos["A"].angle2_us == 300


def test_folded_angle_comes_from_the_other_two_points(points):
    assert folded_angle(A, points) is None
    measure(points, A_square=1184, A_straight=1828)
    assert folded_angle(A, points) == pytest.approx(0.0)
    measure(points, A_folded=620)
    assert folded_angle(A, points) == pytest.approx(11.18, abs=0.01)


def test_limits_round_towards_the_safe_side(points, servos):
    # 7.155 us per degree, and mirrored joints swap ends
    measure(points, A_square=1184, A_straight=1828, G_square=1272, G_straight=628,
            B_down=1083.5, H_down=1473, C_out=1044, I_out=1552.5)
    assert suggest_limits(A, servos["A"], points) == (540, 1756)
    assert suggest_limits(G, servos["G"], points) == (700, 1916)
    assert suggest_limits(B, servos["B"], points) == (762, 1727)
    assert suggest_limits(H, servos["H"], points) == (829, 1795)
    assert suggest_limits(C, servos["C"], points) == (1044, 1366)
    assert suggest_limits(I, servos["I"], points) == (1231, 1552)


def test_limits_are_not_suggested_without_both_points(points, servos):
    with pytest.raises(ValueError, match="A"):
        suggest_limits(A, servos["A"], points)


@pytest.mark.parametrize("joint, us, text", [
    (A, 440, "more folded"), (G, 2028, "more folded"), (A, 2010, "more open"),
    (B, 2010, "closer to level"), (C, 490, "further out"),
])
def test_refit_advice_names_the_direction(joint, us, text):
    advice = refit_advice(joint, us)
    assert text in advice and "one tooth" in advice and joint.letter in advice


def test_no_refit_advice_in_the_normal_range():
    assert refit_advice(A, 540) is None and refit_advice(A, 500) is None


def test_checked_limits_are_remembered(points):
    points.set_limit_checked("A", "low", True)
    points.save()
    again = type(points)(points.path)
    assert again.limit_checked("A", "low") and not again.limit_checked("A", "high")
