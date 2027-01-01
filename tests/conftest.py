"""Shared fixtures. The app always runs on copies of the config files, in test mode."""
import shutil
import sys
from pathlib import Path

import pytest
import serial

ROOT = Path(__file__).parent.parent


@pytest.fixture
def configs(tmp_path, monkeypatch):
    for name in ("config.yml", "servo_config.yml", "pose_config.yml"):
        shutil.copy(ROOT / name, tmp_path / name)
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
