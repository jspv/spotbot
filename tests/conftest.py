"""Shared fixtures. The app always runs on copies of the config files, in test mode."""
import shutil
import sys
from pathlib import Path

import pytest
import serial

ROOT = Path(__file__).parent.parent


@pytest.fixture
def configs(tmp_path, monkeypatch):
    """The app's settings, with the joint values of 2026-12-31, which no calibration changes."""
    shutil.copy(ROOT / "config.yml", tmp_path)
    for name in ("servo_config", "pose_config"):
        shutil.copy(ROOT / "tests" / "data" / f"{name}_2026-12-31.yml", tmp_path / f"{name}.yml")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def app(configs, monkeypatch):
    def no_serial(*args, **kwargs):
        raise AssertionError("test mode opened a serial port")

    monkeypatch.setattr(serial, "Serial", no_serial)
    # None makes any import of RPi.GPIO fail, even on the Pi itself
    monkeypatch.setitem(sys.modules, "RPi", None)
    monkeypatch.setitem(sys.modules, "RPi.GPIO", None)
    from spotbot.spotbot import Spotbot

    return Spotbot(["-t"])
