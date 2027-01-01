"""An upper leg may only swing far forward while its knee is open, or the foot hits the shoulder."""
import pytest

from spotbot.bank import NotReady
from spotbot.folding import knee_clear_us, limited
from spotbot.points import PointFile
from tests.test_bank import bank, events  # noqa: F401

TODAY = "2027-01-02"
CLEAR_A, CLEAR_G = 540 + 45 * 7.16, 1916 - 45 * 7.16


@pytest.fixture
def fold(bank):  # noqa: F811
    bank.points.set("B", "forward_folded", 1004, TODAY)
    bank.points.set("H", "forward_folded", 1450, TODAY)
    return bank


def test_folded_limit_survives_saving_and_is_optional(points):
    assert points.get("B", "forward_folded").us is None
    points.set("B", "forward_folded", 1004, TODAY)
    points.save()
    assert PointFile(points.path).get("B", "forward_folded").us == 1004


def test_knee_is_clear_45_degrees_from_folded(points):
    assert knee_clear_us("A", points) == pytest.approx(CLEAR_A)
    assert knee_clear_us("G", points) == pytest.approx(CLEAR_G)
    points.set("A", "square", 1197.75, TODAY)  # measured, so the servo's own scale is used
    assert knee_clear_us("A", points) == pytest.approx((540 + 1197.75) / 2)


@pytest.mark.parametrize("letter, wanted, here, partner, result", [
    ("B", 900, 1100, [540, 540], 1004),  # folded: stops at the limit
    ("B", 900, 1100, [1000, 1000], 900),  # open
    ("B", 900, 1100, [1000, 700], 1004),  # told to open, but not there yet
    ("B", 900, 1100, [700, 1000], 1004),  # open, but on its way to folding
    ("B", 900, 1100, [None, 0], 1004),  # knee off, so it could be anywhere
    ("B", 940, 950, [540, 540], 950),  # already past: no further
    ("B", 960, 950, [540, 540], 960),  # but it can always come back
    ("H", 1500, 1400, [1916, 1916], 1450), ("H", 1500, 1400, [1500, 1500], 1500),
    ("A", 600, 1000, [1100, 1100], 600),  # upper leg not far forward: fold away
    ("A", 600, 1000, [950, 1100], CLEAR_A), ("A", 600, 1000, [1100, 950], CLEAR_A),
    ("A", 600, 1000, [0, 0], CLEAR_A),
    ("A", 600, 700, [950, 950], 700), ("A", 750, 700, [950, 950], 750),
    ("G", 1900, 1400, [1500, 1500], CLEAR_G), ("G", 1900, 1400, [1400, 1400], 1900),
    ("C", 900, 1259, [], 900),
])
def test_what_one_joint_allows_the_other(fold, letter, wanted, here, partner, result):
    assert limited(letter, wanted, here, partner, fold.points) == pytest.approx(result)


def test_no_rule_until_it_is_measured(bank):  # noqa: F811
    assert limited("B", 900, 1100, [540, 540], bank.points) == 900


def test_nudge_keeps_the_foot_off_the_shoulder(fold):
    fold.power_on()
    for letter in "BA":
        fold.start(letter)
    fold.servos["B"].position_us = 1010
    assert fold.nudge("B", -20)
    assert fold.servos["B"].position_us == 1004 and "A" in fold.held_back
    fold.servos["A"].position_us = 1000
    assert fold.nudge("B", -20)
    assert fold.servos["B"].position_us == 984 and fold.held_back is None
    fold.servos["A"].position_us = 870
    assert fold.nudge("A", -20)
    assert fold.servos["A"].position_us == pytest.approx(CLEAR_A, abs=0.5) and "B" in fold.held_back


def test_knee_cannot_start_folded_while_the_upper_leg_is_forward(fold):
    fold.power_on()
    fold.start("B")
    fold.servos["B"].position_us = 950
    with pytest.raises(NotReady, match="B"):
        fold.start("A")
    assert not fold.servos["A"].position_us
