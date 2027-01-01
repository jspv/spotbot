"""Calibration tests use copies of the values measured on 2026-12-31, never the live files."""
import shutil
from pathlib import Path

import pytest

from spotbot.file_utils import ServoConfiFile
from spotbot.points import PointFile
from spotbot.simulation import SimulatedServoController

DATA = Path(__file__).parent.parent / "data"


@pytest.fixture
def points(tmp_path):
    return PointFile(shutil.copy(DATA / "pose_config_2026-12-31.yml", tmp_path / "pose_config.yml"))


@pytest.fixture
def servo_file(tmp_path):
    path = shutil.copy(DATA / "servo_config_2026-12-31.yml", tmp_path / "servo_config.yml")
    return ServoConfiFile(str(path), SimulatedServoController())


@pytest.fixture
def servos(servo_file):
    return servo_file.servos
