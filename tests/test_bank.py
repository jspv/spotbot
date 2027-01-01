"""The rules for powering and starting servos, checked on the order things really happen."""
import importlib
import sys
import types
from pathlib import Path

import pytest

from spotbot.bank import SPEED, NotReady, ServoBank
from spotbot.file_utils import ServoConfiFile
from spotbot.points import PointFile
from spotbot.Servo.servo_maestro import ServoController
from spotbot.simulation import SimulatedRelay, SimulatedServoController

ROOT = Path(__file__).parent.parent
SET_TARGET = ServoController.SerialCommands.SET_TARGET
SET_SPEED = ServoController.SerialCommands.SET_SPEED


@pytest.fixture
def events():
    return []


@pytest.fixture
def bank(events):
    relay, ctl = SimulatedRelay(), SimulatedServoController()
    servos = ServoConfiFile(str(ROOT / "tests" / "data" / "servo_config_2026-12-31.yml"), ctl).servos
    write, on, off = ctl._port.write, relay.on, relay.off

    def record_write(data):
        if data[2] in (SET_TARGET, SET_SPEED):
            events.append((data[2], data[3], data[4] | data[5] << 7))
        write(data)

    ctl._port.write = record_write
    relay.on = lambda: (events.append("on"), on())
    relay.off = lambda: (events.append("off"), off())
    return ServoBank(servos, ctl, relay, PointFile(ROOT / "tests" / "data" / "pose_config_2026-12-31.yml"))


def zeros(bank):
    return {(SET_TARGET, servo.channel, 0) for servo in bank.servos.values()}


def test_power_on_switches_every_servo_off_first(bank, events):
    bank.ctl._port.positions[5] = 7000  # left over from an earlier run
    bank.power_on()
    assert events[-1] == "on" and set(events[:-1]) == zeros(bank)
    assert bank.powered and bank.servos["B"].position_us == 0


def test_power_stays_off_if_the_maestro_is_silent(bank, events):
    bank.ctl._port.silent = True
    with pytest.raises(NotReady):
        bank.power_on()
    assert "on" not in events and not bank.powered


def test_power_off_opens_the_relay_before_anything_else(bank, events):
    bank.power_on()
    bank.start("A")
    events.clear()
    bank.power_off()
    assert events[0] == "off" and set(events[1:]) == zeros(bank)
    assert not bank.powered


def test_power_off_works_when_the_maestro_is_unreachable(bank):
    bank.power_on()

    def broken(data):
        raise OSError("port gone")

    bank.ctl._port.write = broken
    bank.power_off()
    assert not bank.powered


def test_start_uses_resting_at_slow_speed(bank, events):
    bank.power_on()
    events.clear()
    bank.start("A")
    assert SPEED == 4
    assert events == [(SET_SPEED, 4, 4), (SET_TARGET, 4, 540 * 4)]


def test_start_needs_power(bank, events):
    with pytest.raises(NotReady):
        bank.start("A")
    assert events == []


def test_start_needs_a_saved_position(bank, events):
    bank.power_on()
    bank.points.set("A", "folded", None, None)
    events.clear()
    with pytest.raises(NotReady):
        bank.start("A")
    assert events == []


def test_starting_a_running_servo_does_not_move_it(bank, events):
    bank.power_on()
    bank.start("B")
    bank.nudge("B", -50)
    events.clear()
    bank.start("B")
    assert events == []


def test_nudge_ignores_a_servo_that_is_off(bank, events):
    bank.power_on()
    events.clear()
    assert bank.nudge("A", 10) is False
    assert events == []


def test_nudge_stops_at_the_limit(bank):
    bank.power_on()
    bank.start("A")
    bank.servos["A"].position_us = 1930
    assert bank.nudge("A", 100) is True
    assert bank.servos["A"].position_us == 1936


def test_stop_switches_one_servo_off(bank):
    bank.power_on()
    bank.start("A")
    bank.start("B")
    bank.stop("A")
    assert (bank.servos["A"].position_us, bank.servos["B"].position_us) == (0, 1727.75)


def test_simulated_maestro_keeps_its_own_minimum():
    ctl = SimulatedServoController()
    ctl._port.stored_min[12] = 544 * 4
    ctl.set_target_us(12, 535)
    assert ctl.get_position_us(12) == 544
    ctl.set_targets_us({12: 0})
    assert ctl.get_position_us(12) == 0


@pytest.mark.parametrize("active_high", [True, False])
def test_real_relay_starts_off_and_closes_safely(monkeypatch, active_high):
    calls = []
    gpio = types.ModuleType("RPi.GPIO")
    gpio.BCM, gpio.OUT, gpio.LOW, gpio.HIGH = "bcm", "out", 0, 1
    gpio.setmode = lambda mode: None
    gpio.setup = lambda pin, mode, initial: calls.append(initial)
    gpio.output = lambda pin, value: calls.append(value)
    gpio.cleanup = lambda pin: calls.append("cleanup")
    rpi = types.ModuleType("RPi")
    rpi.GPIO = gpio
    monkeypatch.setitem(sys.modules, "RPi", rpi)
    monkeypatch.setitem(sys.modules, "RPi.GPIO", gpio)
    sys.modules.pop("spotbot.GPIO", None)
    relay = importlib.import_module("spotbot.GPIO").Relay(27, active_high)
    on, off = (1, 0) if active_high else (0, 1)
    relay.on()
    assert relay.is_active()
    relay.close()
    relay.close()
    assert calls == [off, on, off, "cleanup"] and not relay.is_active()
    sys.modules.pop("spotbot.GPIO", None)


def test_a_late_reply_cannot_start_a_servo_that_is_off(bank, events):
    bank.power_on()
    bank.ctl._port._reply = (6900).to_bytes(2, "little")  # answers an earlier question
    events.clear()
    assert bank.nudge("B", 10) is False
    assert events == [] and bank.servos["B"].position_us == 0


def test_nudge_needs_a_known_target(bank, events):
    bank.power_on()
    bank.ctl._port.positions[5] = 6900  # running, but we never started it
    events.clear()
    assert bank.nudge("B", 10) is False and events == []


def test_holding_a_key_does_not_build_up_movement(bank):
    now = [0.0]
    bank.ctl._port.clock = lambda: now[0]
    bank.power_on()
    bank.start("B")
    for _ in range(30):
        bank.nudge("B", -20)
        now[0] += 0.03
    released = bank.servos["B"].position_us
    now[0] += 5
    assert 0 < released - bank.servos["B"].position_us <= 41
