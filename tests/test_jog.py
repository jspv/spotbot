"""The jog tool moves the real robot under keyboard control, so its safety is checked here."""
import importlib.util
import os
import signal
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
spec = importlib.util.spec_from_file_location("jog", TOOLS / "jog.py")
jog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jog)

from tests.test_joint_test import FakeGPIO, Port, restore_signals  # noqa: E402,F401

UP, DOWN = jog.UP, jog.DOWN


def press(keys):
    """Return a key source that plays the given keys, then goes quiet."""
    keys = iter(keys)
    return lambda timeout: next(keys, None)


def drive(keys, channel=5, port=None):
    gpio, port = FakeGPIO(), port or Port()
    result = jog.jog(gpio, port, channel, press(keys), settle=0, idle_limit=0)
    return gpio, port, result


def test_up_key_raises_the_leg_one_step_at_a_time():
    gpio, port, result = drive([UP, UP, " "])
    assert port.targets == [(5, 1752.75), (5, 1757.75), (5, 1762.75), (5, 0)]
    assert gpio.relay == [0, 1, 0]
    assert result == 1762.75


@pytest.mark.parametrize("channel, start", [(4, 560), (12, 564), (0, 1896), (8, 1908)])
def test_knees_start_slightly_open_so_they_never_power_on_pressed_shut(channel, start):
    assert drive([" "], channel)[1].targets == [(channel, start), (channel, 0)]


def test_down_key_opens_the_knee():
    assert drive([DOWN, " "], channel=4)[2] == 565


def test_up_raises_the_leg_on_the_mirrored_side():
    assert drive([UP, " "], channel=8)[2] == 1913


@pytest.mark.parametrize("channel", sorted(jog.JOINTS))
@pytest.mark.parametrize("key", [UP, DOWN])
def test_never_leaves_the_configured_limits(channel, key):
    _, port, _ = drive([key] * 400 + [" "], channel)
    low, high = jog.JOINTS[channel][1:]
    assert all(us == 0 or low <= us <= high for _, us in port.targets)
    assert {ch for ch, _ in port.targets} == {channel}


@pytest.mark.parametrize("key", [" ", "q", "x", "\r", "\x1b", ""])
def test_any_other_key_cuts_power(key):
    gpio, port, _ = drive([UP, key, UP, UP])
    assert gpio.relay == [0, 1, 0]
    assert port.targets == [(5, 1752.75), (5, 1757.75), (5, 0)]


class LimitedPort(Port):
    """A Maestro whose own stored minimum is higher than ours."""

    def write(self, data):
        super().write(data)
        self.positions = [max(p, 600 * 4) if p else 0 for p in self.positions]


@pytest.mark.parametrize("keys", [[UP] * 3 + [" "], [UP] * 3 + [None, " "]], ids=["at once", "after a pause"])
def test_reports_where_the_maestro_really_is(keys):
    assert drive(keys, channel=4, port=LimitedPort())[2] == 600


def test_no_keys_cuts_power():
    gpio, port, _ = drive([UP])
    assert gpio.relay == [0, 1, 0]
    assert port.targets[-1] == (5, 0)


@pytest.mark.parametrize(
    "fault",
    [
        lambda port: port.positions.__setitem__(9, 6000),
        lambda port: setattr(port, "read", lambda size=1: b""),
        lambda port: os.kill(os.getpid(), signal.SIGHUP),
    ],
    ids=["another channel wakes", "Maestro goes silent", "connection lost"],
)
def test_trouble_cuts_power(fault):
    gpio, port = FakeGPIO(), Port(fault)
    with pytest.raises((SystemExit, RuntimeError)):
        jog.jog(gpio, port, 4, press([UP, None, UP, " "]), settle=0, idle_limit=60)
    assert gpio.relay == [0, 1, 0]
    assert port.targets[-1] == (4, 0)


def test_reads_arrow_keys_from_a_terminal():
    master, slave = os.openpty()
    try:
        with jog.keyboard(slave) as get_key:
            for typed, expected in ((b"\x1b[A", UP), (b"\x1b[B", DOWN), (b"\x1bOA", UP), (b" ", " ")):
                os.write(master, typed)
                assert get_key(1) == expected
            assert get_key(0.01) is None
    finally:
        os.close(master)
        os.close(slave)
