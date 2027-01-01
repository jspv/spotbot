"""Measured joint positions, as recorded on the robot."""
import shutil
from pathlib import Path

import pytest

from spotbot.file_utils import ServoConfiFile
from spotbot.points import POINT_NAMES, PointFile, resting_us
from spotbot.simulation import SimulatedServoController

ROOT = Path(__file__).parent.parent
RESTING = {4: 540, 5: 1727.75, 6: 1259, 0: 1916, 1: 828.75, 2: 1337.75,
           12: 544, 13: 1736.75, 14: 1243.25, 8: 1928, 9: 855.75, 10: 1215.25}


@pytest.fixture
def path(tmp_path):
    return Path(shutil.copy(ROOT / "tests" / "data" / "pose_config_2026-12-31.yml", tmp_path / "pose_config.yml"))


def test_file_holds_the_measured_resting_positions(path):
    points = PointFile(path)
    servos = ServoConfiFile(str(ROOT / "tests" / "data" / "servo_config_2026-12-31.yml"), SimulatedServoController()).servos
    assert {s.channel: resting_us(points, s) for s in servos.values()} == RESTING
    for letter, servo in servos.items():
        first, *others = POINT_NAMES[letter]
        assert points.get(letter, first).measured == "2026-12-31"
        assert not points.get(letter, first).check
        assert all(points.get(letter, name).us is None for name in others)


def test_every_joint_has_its_own_kind_of_points():
    assert POINT_NAMES["A"] == ("folded", "square", "straight")
    assert POINT_NAMES["B"] == ("level", "down")
    assert POINT_NAMES["C"] == ("vertical", "out")
    assert sorted(POINT_NAMES) == list("ABCDEFGHIJKL")


def test_values_survive_saving(path):
    points = PointFile(path)
    points.set("A", "square", 1184.25, "2027-01-02", check=True)
    points.save()
    again = PointFile(path).get("A", "square")
    assert (again.us, again.measured, again.check) == (1184.25, "2027-01-02", True)


def test_changing_a_returned_point_does_not_change_the_file_data(path):
    points = PointFile(path)
    points.get("A", "folded").us = 1000
    assert points.get("A", "folded").us == 540


@pytest.mark.parametrize("old, new", [("A:", "Z:"), ("us: 540", "us: 5400"), ("us: 540", "us: high"),
                                      ("  folded:", "  sideways:")])
def test_a_damaged_file_is_named(path, old, new):
    path.write_text(path.read_text().replace(old, new, 1))
    with pytest.raises(SystemExit, match="pose_config.yml"):
        PointFile(path)


def test_a_missing_file_is_named(tmp_path):
    with pytest.raises(SystemExit, match="nowhere.yml"):
        PointFile(tmp_path / "nowhere.yml")
