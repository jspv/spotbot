"""Move ONE joint of the real robot with the arrow keys, to find a position by eye.

THIS SWITCHES ON SERVO POWER AND MOVES THE ROBOT. Run it yourself, beside the robot, with the
body propped up and the leg folded in its lying-down pose. It needs joint_test.py beside it.

    ssh -t pi@patch python3 robot-tools/jog.py 4

Up and down arrows raise and lower the leg by about 0.7 degrees. ANY other key cuts servo power.
So does 30 seconds without a key, losing the connection, or reaching the 3 minute limit.
"""
import contextlib, os, select, signal, subprocess, sys, termios, time, tty

from joint_test import (GET_ERRORS, GET_POSITION, JOINTS, RELAY, SET_SPEED, SET_TARGET, SPEED, active, ask, away,
                        put, stop)

UP, DOWN, STEP = "up", "down", 5
BACKOFF = 20                              # start about 3 degrees open, never pressed against a stop
IDLE_LIMIT, SESSION_LIMIT = 30, 180       # seconds
# Which way the pulse changes to raise the leg, as seen on the robot (5 and 9 are inferred)
RAISE = {4: -1, 5: 1, 6: -1, 0: 1, 1: -1, 2: 1, 12: -1, 13: 1, 14: 1, 8: 1, 9: -1, 10: -1}

@contextlib.contextmanager
def keyboard(fd):
    """Yield get_key(timeout), which returns UP, DOWN, another key's text, or None."""
    saved = termios.tcgetattr(fd)
    def get_key(timeout):
        if not select.select([fd], [], [], timeout)[0]:
            return None
        key = os.read(fd, 16).decode(errors="replace")
        termios.tcflush(fd, termios.TCIFLUSH)        # a held key must not queue up extra moves
        return {"\x1b[A": UP, "\x1bOA": UP, "\x1b[B": DOWN, "\x1bOB": DOWN}.get(key, key)
    try:
        tty.setcbreak(fd)
        yield get_key
    finally:
        with contextlib.suppress(termios.error):
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)

def jog(GPIO, port, ch, get_key, settle=0.6, idle_limit=IDLE_LIMIT):
    """Follow the arrow keys until another key, silence or trouble. Returns the last position."""
    low, high = JOINTS[ch][1:]
    us = away(ch, BACKOFF)
    for s in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT, signal.SIGALRM):
        signal.signal(s, stop)
    if active(port):
        raise SystemExit("REFUSED: a channel is already active")
    GPIO.setwarnings(False); GPIO.setmode(GPIO.BCM)
    GPIO.setup(RELAY, GPIO.OUT, initial=GPIO.LOW)
    signal.alarm(SESSION_LIMIT)
    try:
        put(port, SET_SPEED, ch, SPEED)
        GPIO.output(RELAY, GPIO.HIGH)
        time.sleep(settle)
        put(port, SET_TARGET, ch, round(us * 4))
        last_key = time.monotonic()
        while True:
            print(f"\r  {us:7.2f} us  {'(at its limit)' if us in (low, high) else '':15}", end="", flush=True)
            key = get_key(1)
            if key is None:
                if active(port) - {ch}:
                    raise SystemExit("CUT: another channel became active")
                us = ask(port, GET_POSITION, ch) / 4     # the Maestro may stop at a limit of its own
                if time.monotonic() - last_key >= idle_limit:
                    break
            elif key in (UP, DOWN):
                last_key = time.monotonic()
                us = min(high, max(low, us + STEP * RAISE[ch] * (1 if key == UP else -1)))
                put(port, SET_TARGET, ch, round(us * 4))
                time.sleep(min(settle, 0.1))
            else:
                break
    finally:
        GPIO.output(RELAY, GPIO.LOW)      # power off first, whatever happened
        signal.alarm(0)
        GPIO.cleanup(RELAY)
        with contextlib.suppress(RuntimeError):
            us = ask(port, GET_POSITION, ch) / 4         # where it really was, not where it was sent
        put(port, SET_TARGET, ch, 0)
        put(port, SET_SPEED, ch, 0)
    return us

if __name__ == "__main__":
    channel = int(sys.argv[1])
    low, high = JOINTS[channel][1:]
    print(f"Channel {channel}: starts at {away(channel, BACKOFF)} us, limits {low} to {high}.")
    print("Up/down arrows move the leg. ANY OTHER KEY CUTS SERVO POWER.")
    if input("Hands clear? Press Enter to switch servo power on, or type n to cancel: ").strip():
        sys.exit("Cancelled. Nothing moved.")
    import RPi.GPIO as GPIO, serial
    port = serial.Serial("/dev/ttyS0", 115200, timeout=0.5, write_timeout=1, exclusive=True)
    port.reset_input_buffer()
    # independent backstop: releases the relay even if this process is killed
    subprocess.Popen(["sh", "-c", f"while kill -0 {os.getpid()} 2>/dev/null; do sleep 1; done; raspi-gpio set {RELAY} ip pd"],
                     start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with keyboard(sys.stdin.fileno()) as get_key:
        final = jog(GPIO, port, channel, get_key)
    print(f"\nServo power is off. Channel {channel} finished at {final} us.")
    print("Errors:", ask(port, GET_ERRORS), " Active channels:", sorted(active(port)))
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "jog.log"), "a") as log:
        log.write(f"{time.strftime('%F %T')} channel {channel} {final}\n")
