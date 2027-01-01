"""Degrees and pulses are converted along the line through two measured points."""
import shutil
from pathlib import Path

import pytest

from spotbot.file_utils import ServoConfiFile
from spotbot.Servos import Servo
from spotbot.simulation import SimulatedServoController

CONFIG = Path(__file__).parent / "data" / "servo_config_2026-12-31.yml"


def servo(p1=(300, 0.0), p2=(300, 0.0)):
    Servo.servo_ctl = SimulatedServoController()
    return Servo("A", 4, "Knee", angle1_us=p1[0], angle1_deg=p1[1],
                 angle2_us=p2[0], angle2_deg=p2[1])


@pytest.mark.parametrize(
    "p1, p2, us",
    [((1184.25, 90.0), (1828.75, 180.0), 1506.5), ((1271.5, 90.0), (627.0, 180.0), 949.25)],
    ids=["left knee rises", "right knee falls"],
)
def test_degrees_both_ways(p1, p2, us):
    knee = servo(p1, p2)
    assert knee.us_to_deg(us) == pytest.approx(135.0, abs=0.01)
    assert knee.deg_to_us(135.0) == pytest.approx(us, abs=0.01)


def test_placeholder_points_give_no_angle():
    knee = servo()
    assert knee.us_to_deg(1500) is None and knee.deg_to_us(90) is None
    knee.position_us = 1500
    assert knee.position_angle is None
    with pytest.raises(ValueError):
        knee.position_angle = 90


def test_position_can_be_set_and_read_in_degrees():
    knee = servo((1184.25, 90.0), (1828.75, 180.0))
    assert knee.position_angle is None  # off
    knee.position_angle = 135
    assert knee.position_us == 1506.5
    assert knee.position_angle == pytest.approx(135.0, abs=0.05)


def test_saving_servo_config_keeps_quarter_us(tmp_path):
    path = tmp_path / "servo_config.yml"
    shutil.copy(CONFIG, path)
    config = ServoConfiFile(str(path), SimulatedServoController())
    config.servos["A"].angle1_us = 1184.25
    config.save()
    reloaded = ServoConfiFile(str(path), SimulatedServoController())
    assert reloaded.servos["A"].angle1_us == 1184.25
