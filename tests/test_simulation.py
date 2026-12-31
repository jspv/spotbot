"""Test mode (-t) must run the whole app without touching any hardware."""
import asyncio
import sys
from pathlib import Path

import pytest
import serial

from spotbot.spotbot import Spotbot

ROOT = Path(__file__).parent.parent


@pytest.fixture
def app(monkeypatch):
    def no_serial(*args, **kwargs):
        raise AssertionError("test mode opened a serial port")

    monkeypatch.setattr(serial, "Serial", no_serial)
    # None makes any import of RPi.GPIO fail, even on the Pi itself
    monkeypatch.setitem(sys.modules, "RPi", None)
    monkeypatch.setitem(sys.modules, "RPi.GPIO", None)
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(sys, "argv", ["spotbot", "-t"])
    return Spotbot()


def run_in_app(app, action=lambda: None):
    async def go():
        async with app.run_test() as pilot:
            action()
            await pilot.pause()

    asyncio.run(go())


def test_app_starts_with_all_servos_off(app):
    run_in_app(app)
    assert len(app.servo_data) == 12
    assert all(servo.position_us == 0 for servo in app.servos.values())


def test_simulated_servo_reports_the_position_it_was_sent(app):
    app.servos["A"].position_us = 1500
    assert app.servos["A"].position_us == 1500
    assert app.servos["B"].position_us == 0


def test_simulated_servo_obeys_configured_limits(app):
    app.servos["A"].position_us = 3000
    assert app.servos["A"].position_us == app.servos["A"].max_us


def test_simulated_servo_can_be_switched_off(app):
    app.servos["A"].position_us = 1500
    app.servos["A"].stop()
    assert app.servos["A"].position_us == 0


def test_simulator_tracks_multiple_target_command(app):
    app.servo_ctl.set_targets_us({4: 1500, 5: 1600})
    assert app.servos["A"].position_us == 1500
    assert app.servos["B"].position_us == 1600


def test_increment_does_not_move_servo_past_its_limit(app):
    app.servo_mode = "us"
    app.servos["A"].position_us = 1900

    def increment():
        app.body.servomap.selection = ["A"]
        app.action_servo_increment()

    run_in_app(app, increment)
    assert app.servos["A"].position_us == app.servos["A"].max_us


def test_relay_starts_off_and_is_simulated(app):
    assert app.relay.is_active() is False
    app.relay.toggle()
    assert app.relay.is_active() is True
