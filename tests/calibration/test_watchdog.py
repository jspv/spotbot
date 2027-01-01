"""Servo power must go off however the app ends. These tests use real processes."""
import os
import select
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from spotbot.watchdog import release_command, start_watchdog

ROOT = Path(__file__).parent.parent.parent

PARENT = """
import sys, time
from spotbot.watchdog import start_watchdog
start_watchdog(["touch", sys.argv[1]])
print("ready", flush=True)
time.sleep(float(sys.argv[2]))
"""

APP = """
import sys
from spotbot.spotbot import Spotbot
app = Spotbot(["-t"])
relay, off = app.relay, app.relay.off
def record():
    off()
    open(sys.argv[1], "a").write("off ")
async def pilot(pilot):
    app.bank.power_on()
    relay.off = record
    print("ready", file=sys.__stdout__, flush=True)  # Textual takes over sys.stdout
app.run(headless=True, auto_pilot=pilot)
"""


@pytest.fixture
def launch():
    started = []

    def start(code, *args):
        process = subprocess.Popen([sys.executable, "-c", code, *map(str, args)], cwd=ROOT,
                                   stdout=subprocess.PIPE, text=True)
        started.append(process)
        assert select.select([process.stdout], [], [], 8)[0], "didn't start"
        assert "ready" in process.stdout.readline()
        return process

    yield start
    for process in started:
        process.kill()
        process.wait()


def appears(path, within):
    end = time.monotonic() + within
    while time.monotonic() < end:
        if path.exists():
            return True
        time.sleep(0.02)
    return False


def test_releases_when_the_app_is_killed(launch, tmp_path):
    released = tmp_path / "released"
    parent = launch(PARENT, released, 20)
    assert not appears(released, 0.7), "released while the app was still running"
    parent.kill()
    parent.wait()
    assert appears(released, 2)


def test_releases_after_a_normal_exit(launch, tmp_path):
    parent = launch(PARENT, tmp_path / "released", 0.1)
    parent.wait()
    assert appears(tmp_path / "released", 2)


def test_ignores_the_terminal_closing(tmp_path):
    released = tmp_path / "released"
    watchdog = start_watchdog(["touch", str(released)])
    time.sleep(0.2)
    for s in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        os.kill(watchdog.pid, s)
    assert not appears(released, 0.5) and watchdog.poll() is None
    watchdog.stdin.close()
    assert appears(released, 2)
    watchdog.wait()


@pytest.mark.parametrize("sig", [signal.SIGHUP, signal.SIGTERM])
def test_lost_connection_cuts_power_and_ends_the_app(launch, tmp_path, sig):
    log = tmp_path / "relay"
    process = launch(APP, log)
    process.send_signal(sig)
    assert appears(log, 2)
    assert process.wait(5) is not None


def test_release_command_matches_the_relay(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: name if name == "raspi-gpio" else None)
    assert release_command(27, True) == ["raspi-gpio", "set", "27", "ip", "pd"]
    assert release_command(5, False) == ["raspi-gpio", "set", "5", "ip", "pu"]
    monkeypatch.setattr("shutil.which", lambda name: name if name == "pinctrl" else None)
    assert release_command(27, True)[0] == "pinctrl"  # newer Raspberry Pi OS
    monkeypatch.setattr("shutil.which", lambda name: None)
    with pytest.raises(SystemExit, match="raspi-gpio"):
        release_command(27, True)


def test_the_real_relay_gets_a_watchdog(configs, monkeypatch):
    """Everything up to the serial port is real here, except the GPIO library."""
    import types

    import spotbot.spotbot as module

    class Relay:
        def __init__(self, gpio, active_high):
            started.append(("relay", gpio))

        def close(self):
            started.append("closed")

    started = []
    monkeypatch.setitem(sys.modules, "spotbot.GPIO", types.SimpleNamespace(Relay=Relay))
    monkeypatch.setattr(module, "release_command", lambda gpio, high: ["release", gpio, high])
    monkeypatch.setattr(module, "start_watchdog", lambda command: started.append(command))

    def no_port(**settings):
        raise OSError("no such device")

    monkeypatch.setattr("serial.Serial", no_port)
    with pytest.raises(SystemExit, match="Maestro did not answer"):
        module.Spotbot([])
    assert started == [["release", 27, True], ("relay", 27), "closed"]
