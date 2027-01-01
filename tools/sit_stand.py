"""Sit, stand and lie down, one key press at a time.

WITHOUT -t THIS SWITCHES ON SERVO POWER AND MOVES THE ROBOT. Only run it beside the robot, with its
legs folded in the Resting pose. The first time, prop the body up so the legs hang free.

From the top of the repo:

    uv run python tools/sit_stand.py -t     # simulator
    uv run python tools/sit_stand.py        # the real robot

Enter starts the next move: sit, stand, lie down, and round again. SPACE CUTS SERVO POWER AT ONCE, and
the robot drops. q lies down first, then cuts the power. 1 to 5 set the speed of the next move, from slow
to fast.

While it's standing, b moves the body forward, back, left, right, down and up with the feet planted. f leans
over and lifts one foot, a different one each time.
"""
import argparse
import contextlib
import os
import select
import signal
import sys
import termios
import time
import tty
from pathlib import Path

from spotbot.calibration.session import NotNow
from spotbot.motion import LEGS, NEXT, SPEEDS, TOUR, BodySession
from spotbot.spotbot import Spotbot

TICK = 0.02  # seconds
LOG = Path.home() / "sit_stand.log"  # what the real robot was told to do
DOING = {"sit": "Sitting", "stand": "Standing up", "resting": "Lying down", TOUR: "Moving the body around",
         **{f"lift {leg}": f"Lifting the {leg} foot" for leg in LEGS}}
DONE = {"sit": "Sitting.", "stand": "Standing.", "resting": "Lying down."}
VERB = {"sit": "sit", "stand": "stand up", "resting": "lie down"}


@contextlib.contextmanager
def keyboard(fd):
    """Keys arrive one at a time, and none of them can freeze the program."""
    saved = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        mode = termios.tcgetattr(fd)
        mode[0] &= ~termios.IXON  # Ctrl-S would stop our output, and then us
        termios.tcsetattr(fd, termios.TCSANOW, mode)
        signal.signal(signal.SIGTSTP, signal.SIG_IGN)  # Ctrl-Z would leave the servos on
        yield
    finally:
        with contextlib.suppress(termios.error):
            termios.tcsetattr(fd, termios.TCSANOW, saved)


def note(text: str) -> None:
    """Add a line to the log. Never lets a full or broken disk get in the way."""
    with contextlib.suppress(OSError), LOG.open("a") as log:
        log.write(f"{time.strftime('%F %T')} {text}\n")


def read_keys(fd, timeout) -> bytes | None:
    """Everything typed so far, or None if the terminal has gone."""
    if not select.select([fd], [], [], timeout)[0]:
        return b""
    try:
        return os.read(fd, 1024) or None
    except OSError:
        return None


def next_foot(session) -> str:
    return LEGS[session.feet_lifted % len(LEGS)]


def status(session) -> str:
    if session.phase == "starting":
        return "Starting the servos, one at a time"
    if session.heading:
        return f"{DOING[session.heading]}..."
    if session.at_stop:
        return f"Servo {', '.join(sorted(session.at_stop))} stopped short. Press q to lie down."
    if session.ready:
        extra = f"b: body moves   f: lift {next_foot(session)} foot   " if session.place == "stand" else ""
        return f"{DONE[session.place]} Enter: {VERB[NEXT[session.place]]}   {extra}1-5: speed (now {session.speed})   q: lie down and finish   SPACE: CUT POWER"
    return ""


def press(session, keys: bytes) -> str | None:
    """Act on some keys. Returns a message if one can't be done now."""
    if b" " in keys:  # wherever it is among them
        session.cut("Space was pressed")
    elif keys:
        session.key_pressed(time.monotonic())
        if keys in (b"q", b"Q"):
            session.finish()
        elif keys.isdigit() and int(keys) in SPEEDS:
            session.speed = int(keys)
        elif keys in (b"\n", b"\r", b"b", b"B", b"f", b"F"):
            try:
                if keys in b"bB":
                    session.perform(TOUR)
                elif keys in b"fF":
                    session.perform(f"lift {next_foot(session)}")
                    session.feet_lifted += 1
                else:
                    session.next()
            except NotNow as error:
                return str(error)
    return None


def run(session, fd, log=lambda text: None) -> None:
    """Move until power is cut, for whatever reason."""
    shown = took = heading = None
    log("power on")
    session.feet_lifted = 0
    session.power_on(time.monotonic())
    due = time.monotonic()
    while True:
        session.tick(time.monotonic())
        if session.phase == "cut":
            session.tick(time.monotonic())  # tells every servo to stop
            log(f"power off: {session.cut_reason}")
            return
        if session.took != took:
            took = session.took
            line = "That took {:.1f} s, planned {:.1f} s".format(*took)
            print(line, flush=True)
            log(line)
        if session.heading != heading:
            heading = session.heading
            if heading:
                log(f"{heading}, speed {session.speed}")
        text = status(session)
        if text and text != shown:
            print(text, flush=True)
            shown = text
        due = max(due + TICK, time.monotonic())
        while (wait := due - time.monotonic()) > 0 and session.phase != "cut":
            keys = read_keys(fd, wait)
            if keys is None:
                session.cut("The terminal closed")
            elif message := press(session, keys):
                print(message, flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Sit, stand and lie down, one key press at a time.")
    parser.add_argument("-t", "--test", action="store_true", help="use the simulator; nothing moves")
    simulate = parser.parse_args().test
    if not sys.stdin.isatty():
        sys.exit("This needs a terminal. Over ssh, use ssh -t")

    def stop(signum, frame):
        sys.exit(f"Stopped by signal {signum}. Servo power is off.")

    for name in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(name, stop)
    robot = Spotbot(["-t"] if simulate else [])  # never shown: it connects, and sets up the watchdog
    try:
        print("Checking every move first...", flush=True)
        session = BodySession(robot.bank)
        print("SIMULATOR: nothing will move." if simulate else "THIS MOVES THE REAL ROBOT.")
        print("Fold its legs into the Resting pose, and keep hands clear. The servos can jump as they start.")
        print("SPACE CUTS SERVO POWER AT ONCE. If the robot is up, it drops.")
        if input("Press Enter to switch servo power on, or type n to cancel: ").strip():
            sys.exit("Cancelled. Nothing moved.")
        with keyboard(sys.stdin.fileno()):
            run(session, sys.stdin.fileno(), (lambda text: None) if simulate else note)
        print(f"{session.cut_reason}. Servo power is off.")
    except NotNow as error:
        sys.exit(str(error))
    except EOFError:
        sys.exit("Cancelled. Nothing moved.")
    finally:
        robot.shut_down()


if __name__ == "__main__":
    main()
