"""The joint test moves the real robot, so its safety behaviour is checked here first."""
import importlib.util
import os
import signal
import time
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from spotbot.simulation import SimulatedMaestroPort

ROOT = Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("joint_test", ROOT / "tools/joint_test.py")
joint_test = importlib.util.module_from_spec(spec)
spec.loader.exec_module(joint_test)

CHANNELS = sorted(joint_test.JOINTS)
LARGE = {"wiggle": 110, "speed": 4}


class FakeGPIO:
    OUT, BCM, LOW, HIGH = "out", "bcm", 0, 1

    def __init__(self):
        self.relay = []

    def setwarnings(self, flag):
        pass

    def setmode(self, mode):
        pass

    def setup(self, pin, mode, initial):
        self.relay.append(initial)

    def output(self, pin, value):
        self.relay.append(value)

    def cleanup(self, pin):
        pass


class Port(SimulatedMaestroPort):
    """Simulated Maestro that records targets and can fail after the second one."""

    def __init__(self, fault=None):
        super().__init__()
        self.targets = []
        self.fault, self.fault_after = fault, 2

    def write(self, data):
        super().write(data)
        if data[2] == joint_test.SET_TARGET:
            self.targets.append((data[3], (data[4] | data[5] << 7) / 4))
            if self.fault and len(self.targets) == self.fault_after:
                self.fault(self)


@pytest.fixture(autouse=True)
def restore_signals():
    watched = (signal.SIGHUP, signal.SIGTERM, signal.SIGINT, signal.SIGALRM)
    saved = {s: signal.getsignal(s) for s in watched}
    yield
    for s, handler in saved.items():
        signal.signal(s, handler)


def test_sends_exactly_the_expected_moves():
    gpio, port = FakeGPIO(), Port()
    joint_test.run(gpio, port, 4, pause=0)
    assert port.targets == [(4, us) for us in (540, 576, 540, 576, 540, 0)]
    assert gpio.relay == [0, 1, 0]


@pytest.mark.parametrize("size", [{}, LARGE], ids=["small", "large"])
@pytest.mark.parametrize("channel", CHANNELS)
def test_moves_one_channel_within_its_limits(channel, size):
    gpio, port = FakeGPIO(), Port()
    joint_test.run(gpio, port, channel, pause=0, **size)
    low, high = joint_test.JOINTS[channel][1:]
    assert {ch for ch, _ in port.targets} == {channel}
    assert all(us == 0 or low <= us <= high for _, us in port.targets)
    assert port.positions[channel] == 0
    assert gpio.relay == [0, 1, 0]


def test_limits_match_the_servo_config():
    config = YAML().load((ROOT / "tests" / "data" / "servo_config_2026-12-31.yml").read_text())
    limits = {s["channel"]: (s["min_us"], s["max_us"]) for s in config.values()}
    assert {ch: j[1:] for ch, j in joint_test.JOINTS.items()} == limits


def wake_another_channel(port):
    port.positions[16] = 6000     # no servo is connected there


def go_silent(port):
    port.read = lambda size=1: b""


@pytest.mark.parametrize(
    "fault",
    [
        wake_another_channel,
        go_silent,
        lambda port: os.kill(os.getpid(), signal.SIGTERM),
        lambda port: os.kill(os.getpid(), signal.SIGHUP),
    ],
    ids=["another channel wakes", "Maestro goes silent", "SIGTERM", "SIGHUP"],
)
def test_cuts_power_and_stops_the_servo_on_trouble(fault):
    gpio, port = FakeGPIO(), Port(fault)
    with pytest.raises((SystemExit, RuntimeError)):
        joint_test.run(gpio, port, 4, pause=0)
    assert gpio.relay == [0, 1, 0]
    assert port.targets[-1] == (4, 0)
    assert len(port.targets) < 6


def test_refuses_if_a_channel_is_already_active():
    gpio, port = FakeGPIO(), Port()
    wake_another_channel(port)
    with pytest.raises(SystemExit, match="REFUSED"):
        joint_test.run(gpio, port, 4, pause=0)
    assert gpio.relay == [] and port.targets == []


def test_refuses_an_oversized_move():
    gpio, port = FakeGPIO(), Port()
    with pytest.raises(SystemExit, match="REFUSED"):
        joint_test.run(gpio, port, 4, pause=0, wiggle=300)
    assert gpio.relay == [] and port.targets == []


KNEES = {4, 0, 12, 8}


def test_knees_open_and_close_together():
    gpio, port = FakeGPIO(), Port()
    joint_test.run_knees(gpio, port, scale=0)
    folded = [(4, 540), (0, 1916), (12, 544), (8, 1928)]
    open_15 = [(4, 650), (0, 1806), (12, 654), (8, 1818)]
    open_30 = [(4, 760), (0, 1696), (12, 764), (8, 1708)]
    off = [(ch, 0) for ch in (4, 0, 12, 8)]
    assert port.targets == folded + open_15 + folded + open_30 + folded + off
    assert gpio.relay == [0, 1, 0]


def test_upper_legs_swing_down_and_back_together():
    gpio, port = FakeGPIO(), Port()
    joint_test.run_uppers(gpio, port, scale=0)
    level = [(5, 1727.75), (1, 828.75), (13, 1736.75), (9, 855.75)]
    down_10 = [(5, 1652.75), (1, 903.75), (13, 1661.75), (9, 930.75)]
    down_20 = [(5, 1577.75), (1, 978.75), (13, 1586.75), (9, 1005.75)]
    off = [(ch, 0) for ch in (5, 1, 13, 9)]
    assert port.targets == level + down_10 + level + down_20 + level + off
    assert gpio.relay == [0, 1, 0]


def test_shoulders_swing_outwards_and_back_together():
    """Outwards is a lower pulse on 6 and 10, and a higher one on 2 and 14. Inwards is the body."""
    gpio, port = FakeGPIO(), Port()
    joint_test.run_shoulders(gpio, port, scale=0)
    vertical = [(6, 1259), (2, 1337.75), (14, 1243.25), (10, 1215.25)]
    out_10 = [(6, 1184), (2, 1412.75), (14, 1318.25), (10, 1140.25)]
    out_20 = [(6, 1109), (2, 1487.75), (14, 1393.25), (10, 1065.25)]
    off = [(ch, 0) for ch in (6, 2, 14, 10)]
    assert port.targets == vertical + out_10 + vertical + out_20 + vertical + off
    assert gpio.relay == [0, 1, 0]


def test_all_twelve_joints_move_together():
    gpio, port = FakeGPIO(), Port()
    joint_test.run_all(gpio, port, scale=0)
    order = (6, 2, 14, 10, 5, 1, 13, 9, 4, 0, 12, 8)
    home = [(ch, joint_test.JOINTS[ch][0]) for ch in order]
    # outwards, down and open: the signs seen on the robot
    signs = dict(zip(order, (-1, 1, 1, -1, -1, 1, -1, 1, 1, -1, 1, -1)))
    out_10 = [(ch, us + 75 * signs[ch]) for ch, us in home]
    out_20 = [(ch, us + 150 * signs[ch]) for ch, us in home]
    off = [(ch, 0) for ch in order]
    assert port.targets == home + home + out_10 + home + out_20 + home + off
    assert gpio.relay == [0, 1, 0]


def test_cuts_power_if_a_servo_switches_itself_off():
    """A dip in the supply can reset the Maestro, which then forgets its servos."""
    gpio, port = FakeGPIO(), Port(lambda port: port.positions.__setitem__(4, 0))
    with pytest.raises(SystemExit, match="CUT"):
        joint_test.run_knees(gpio, port, scale=0)
    assert gpio.relay == [0, 1, 0]


GROUPS = pytest.mark.parametrize(
    "run_group, group",
    [("run_knees", KNEES), ("run_uppers", {5, 1, 13, 9}), ("run_shoulders", {6, 2, 14, 10}),
     ("run_all", set(joint_test.JOINTS))],
    ids=["knees", "uppers", "shoulders", "all"],
)


@GROUPS
def test_groups_move_at_the_same_slow_speed(run_group, group):
    speeds = {}

    class SpeedPort(Port):
        def write(self, data):
            super().write(data)
            if data[2] == joint_test.SET_SPEED and data[4]:
                speeds[data[3]] = data[4]

    getattr(joint_test, run_group)(FakeGPIO(), SpeedPort(), scale=0)
    assert speeds == {ch: 4 for ch in group}


@GROUPS
@pytest.mark.parametrize("after", [2, 7], ids=["while starting", "while moving"])
@pytest.mark.parametrize(
    "fault",
    [wake_another_channel, go_silent, lambda port: os.kill(os.getpid(), signal.SIGTERM)],
    ids=["another channel wakes", "Maestro goes silent", "SIGTERM"],
)
def test_groups_cut_power_and_stop_every_servo_on_trouble(fault, after, run_group, group):
    gpio, port = FakeGPIO(), Port()
    port.fault, port.fault_after = fault, after
    with pytest.raises((SystemExit, RuntimeError)):
        getattr(joint_test, run_group)(gpio, port, scale=0)
    assert gpio.relay == [0, 1, 0]
    assert {ch for ch, us in port.targets[-len(group):] if us == 0} == group


def test_refuses_a_step_outside_the_limits():
    gpio, port = FakeGPIO(), Port()
    with pytest.raises(SystemExit, match="REFUSED"):
        joint_test.play(gpio, port, [({4: 500}, 0)], speed=4)
    assert gpio.relay == [] and port.targets == []


def test_refuses_a_jump_between_steps():
    gpio, port = FakeGPIO(), Port()
    with pytest.raises(SystemExit, match="REFUSED"):
        joint_test.play(gpio, port, [({4: 640}, 0), ({4: 1200}, 0)], speed=4)
    assert gpio.relay == [] and port.targets == []


def test_slow_safety_checks_do_not_make_the_run_longer():
    """On the robot, checking all channels takes about 0.5 s. That once used up the time limit."""

    class SlowPort(Port):
        def read(self, size=1):
            time.sleep(0.005)
            return super().read(size)

    started = time.monotonic()
    joint_test.play(FakeGPIO(), SlowPort(), [({4: us}, 0.2) for us in (640, 676) * 3], speed=4)
    assert time.monotonic() - started < 6 * 0.2 + 0.35
