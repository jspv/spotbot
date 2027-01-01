"""The script itself, in a pseudo-terminal and always with the simulator."""
import os
import pty
import select
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent


class Terminal:
    def __init__(self):
        self.fd, other = pty.openpty()
        self.process = subprocess.Popen([sys.executable, "tools/sit_stand.py", "-t"], cwd=ROOT,
                                        stdin=other, stdout=other, stderr=other, start_new_session=True,
                                        preexec_fn=lambda: __import__("fcntl").ioctl(0, __import__("termios").TIOCSCTTY, 0))
        os.close(other)
        self.text = ""

    def wait_for(self, words, limit=20):
        end = time.monotonic() + limit
        while words not in self.text:
            assert time.monotonic() < end, f"no {words!r} in {self.text!r}"
            if select.select([self.fd], [], [], 0.1)[0]:
                try:
                    self.text += os.read(self.fd, 4096).decode()
                except OSError:
                    assert words in self.text, self.text
        self.text = self.text.split(words, 1)[1]

    def type(self, keys):
        os.write(self.fd, keys)

    def power_on(self):
        self.wait_for("type n to cancel")
        self.type(b"\n")
        self.wait_for("Starting the servos")


@pytest.fixture
def terminal():
    terminal = Terminal()
    yield terminal
    terminal.process.kill()
    terminal.process.wait()


def test_space_among_other_keys_cuts_power_after_ctrl_s_and_ctrl_z(terminal):
    terminal.power_on()
    terminal.type(b"\x13\x1a")
    time.sleep(0.3)
    terminal.type(b"\nx ")
    terminal.wait_for("Space was pressed. Servo power is off.", limit=3)
    assert terminal.process.wait(5) == 0


def test_enter_sits_then_space_cuts(terminal):
    terminal.power_on()
    terminal.wait_for("Enter: sit")
    terminal.type(b"\n")
    terminal.wait_for("Sitting...")
    terminal.type(b"\n")
    terminal.wait_for("Still moving")
    terminal.wait_for("Enter: stand up")
    terminal.type(b" ")
    terminal.wait_for("Servo power is off", limit=3)


def test_cancel_moves_nothing(terminal):
    terminal.wait_for("type n to cancel")
    terminal.type(b"n\n")
    terminal.wait_for("Nothing moved")


@pytest.mark.parametrize("sent", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_signals_stop_it(terminal, sent):
    terminal.power_on()
    terminal.process.send_signal(sent)
    terminal.wait_for("Servo power is off", limit=3)
    assert terminal.process.wait(5)


def test_needs_a_terminal():
    done = subprocess.run([sys.executable, "tools/sit_stand.py", "-t"], cwd=ROOT, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, check=False)
    assert "needs a terminal" in done.stderr


def test_standing_keys(terminal):
    terminal.power_on()
    terminal.wait_for("Enter: sit")
    for keys, answer in ((b"5", "now 5"), (b"b", "has to be standing"), (b"\n", "Enter: stand up"),
                         (b"\n", "f: lift front left foot"), (b"b", "Moving the body around"),
                         (b"f", "Still moving"), (b"", "f: lift front left foot"), (b"f", "Lifting the front left"),
                         (b"", "f: lift front right foot"), (b"q", "Finished. Servo power is off.")):
        if keys:
            terminal.type(keys)
        terminal.wait_for(answer)
