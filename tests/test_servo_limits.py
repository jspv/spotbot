"""Travel limits must hold for the bytes actually sent to the Maestro."""
from pathlib import Path

import pytest
import serial

from spotbot import Servos
from spotbot.file_utils import ServoConfiFile
from spotbot.Servo.servo_maestro import ServoController

SERVO_CONFIG = str(Path(__file__).parent / "data" / "servo_config_2026-12-31.yml")
SET_TARGET = 0x04
SET_MULTIPLE_TARGETS = 0x1F


class RecordingPort:
    """Stands in for the serial port and keeps each command written to it."""

    def __init__(self, *args, **kwargs):
        self.commands = []

    def write(self, data):
        self.commands.append(bytes(data)[2:])  # drop lead-in and device number

    def flush(self):
        pass

    def close(self):
        pass

    def sent_targets_us(self):
        """Return (channel, microseconds) pairs in the order they were sent."""
        sent = []
        for cmd in self.commands:
            if cmd[0] == SET_TARGET:
                sent.append((cmd[1], (cmd[2] | cmd[3] << 7) / 4))
            elif cmd[0] == SET_MULTIPLE_TARGETS:
                for i in range(cmd[1]):
                    lsb, msb = cmd[3 + 2 * i : 5 + 2 * i]
                    sent.append((cmd[2] + i, (lsb | msb << 7) / 4))
        return sent


@pytest.fixture
def controller(monkeypatch):
    monkeypatch.setattr(serial, "Serial", RecordingPort)
    monkeypatch.setattr(Servos.Servo, "servo_ctl", None)
    return ServoController()


@pytest.mark.parametrize(
    "requested, expected", [(100, 600), (600, 600), (1500, 1500), (3000, 1900)]
)
def test_single_target_is_sent_within_range(controller, requested, expected):
    controller.set_range(3, 600, 1900)
    controller.set_target_us(3, requested)
    assert controller._port.sent_targets_us() == [(3, expected)]


def test_negative_target_is_raised_to_minimum(controller):
    controller.set_range(3, 600, 1900)
    controller.set_target_us(3, -50)
    assert controller._port.sent_targets_us() == [(3, 600)]


def test_stop_still_sends_off_when_range_is_set(controller):
    controller.set_range(3, 600, 1900)
    controller.stop_channel(3)
    assert controller._port.sent_targets_us() == [(3, 0)]


def test_multiple_targets_are_sent_within_range(controller):
    for channel in (0, 1, 5):
        controller.set_range(channel, 600, 1900)
    controller.set_targets_us({0: 100, 1: 3000, 5: 2500})
    assert controller._port.sent_targets_us() == [(0, 600), (1, 1900), (5, 1900)]


def test_multiple_targets_can_switch_servos_off(controller):
    for channel in (0, 1):
        controller.set_range(channel, 600, 1900)
    controller.set_targets_us({0: 0, 1: 1500})
    assert controller._port.sent_targets_us() == [(0, 0), (1, 1500)]


def test_configured_limits_apply_to_every_servo(controller):
    servos = ServoConfiFile(SERVO_CONFIG, controller).servos
    assert len(servos) == 12
    for servo in servos.values():
        controller._port.commands.clear()
        servo.position_us = 3000
        servo.position_us = 300
        assert controller._port.sent_targets_us() == [
            (servo.channel, servo.max_us),
            (servo.channel, servo.min_us),
        ]
