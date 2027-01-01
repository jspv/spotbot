"""Joint names must match what each channel moved on the robot on 2026-12-31."""
from pathlib import Path

from ruamel.yaml import YAML

JOINTS = ("Knee", "Upper", "Shoulder")
LEGS = {"Front-LEFT": 4, "Front-RIGHT": 0, "Rear-LEFT": 12, "Rear-RIGHT": 8}


def test_descriptions_match_the_robot():
    path = Path(__file__).parent.parent / "servo_config.yml"
    config = YAML().load(path.read_text())
    assert {s["channel"]: s["description"] for s in config.values()} == {
        first + i: f"{leg}-{joint}"
        for leg, first in LEGS.items()
        for i, joint in enumerate(JOINTS)
    }


def test_the_files_in_use_can_be_loaded():
    from spotbot.file_utils import ServoConfiFile
    from spotbot.points import PointFile, resting_us
    from spotbot.simulation import SimulatedServoController

    root = Path(__file__).parent.parent
    points = PointFile(root / "pose_config.yml")
    servos = ServoConfiFile(str(root / "servo_config.yml"), SimulatedServoController()).servos
    for servo in servos.values():
        # limits are whole numbers, so a position can be just outside
        assert servo.min_us - 1 < resting_us(points, servo) < servo.max_us + 1
