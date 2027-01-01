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
    assert port.targets == [(4, us) for us in (640, 676, 640, 676, 640, 0)]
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
    config = YAML().load((ROOT / "servo_config.yml").read_text())
    limits = {s["channel"]: (s["min_us"], s["max_us"]) for s in config.values()}
    assert {ch: j[1:] for ch, j in joint_test.JOINTS.items()} == limits


def wake_another_channel(port):
    port.positions[9] = 6000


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
    folded = [(4, 640), (0, 1936), (12, 600), (8, 1933.75)]
    open_15 = [(4, 750), (0, 1826), (12, 710), (8, 1823.75)]
    open_30 = [(4, 860), (0, 1716), (12, 820), (8, 1713.75)]
    off = [(ch, 0) for ch in (4, 0, 12, 8)]
    assert port.targets == folded + open_15 + folded + open_30 + folded + off
    assert gpio.relay == [0, 1, 0]


def test_knees_move_at_the_same_slow_speed():
    speeds = {}

    class SpeedPort(Port):
        def write(self, data):
            super().write(data)
            if data[2] == joint_test.SET_SPEED and data[4]:
                speeds[data[3]] = data[4]

    joint_test.run_knees(FakeGPIO(), SpeedPort(), scale=0)
    assert speeds == {ch: 4 for ch in KNEES}


@pytest.mark.parametrize("after", [2, 7], ids=["while starting", "while moving"])
@pytest.mark.parametrize(
    "fault",
    [wake_another_channel, go_silent, lambda port: os.kill(os.getpid(), signal.SIGTERM)],
    ids=["another channel wakes", "Maestro goes silent", "SIGTERM"],
)
def test_knees_cut_power_and_stop_every_servo_on_trouble(fault, after):
    gpio, port = FakeGPIO(), Port()
    port.fault, port.fault_after = fault, after
    with pytest.raises((SystemExit, RuntimeError)):
        joint_test.run_knees(gpio, port, scale=0)
    assert gpio.relay == [0, 1, 0]
    assert {ch for ch, us in port.targets[-4:] if us == 0} == KNEES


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


def test_fold_closes_the_front_left_knee_in_small_steps():
    gpio, port = FakeGPIO(), Port()
    joint_test.run_fold(gpio, port, scale=0)
    assert port.targets == [(4, us) for us in (640, 630, 620, 610, 600, 0)]
    assert gpio.relay == [0, 1, 0]


@pytest.mark.parametrize("fault", [wake_another_channel, go_silent])
def test_fold_cuts_power_on_trouble(fault):
    gpio, port = FakeGPIO(), Port(fault)
    with pytest.raises((SystemExit, RuntimeError)):
        joint_test.run_fold(gpio, port, scale=0)
    assert gpio.relay == [0, 1, 0]
    assert port.targets[-1] == (4, 0)
