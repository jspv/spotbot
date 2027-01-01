"""Move ONE joint of the real robot by about 5 degrees, or 15 with "large".

With "knees" instead of a channel, open and close all four knees together, by 15 then 30 degrees.
With "uppers", swing all four upper legs down from level and back together, by 10 then 20.
With "shoulders", swing all four legs outwards from vertical and back together, by 10 then 20.
With "all", do all twelve joints at once. This needs "timeout -s TERM 25" in the command below.

THIS SWITCHES ON SERVO POWER AND MOVES THE ROBOT. Only run it with someone beside the robot
who has agreed to this move, the body propped up, and the legs folded in their lying-down pose.
The first move can be a quick jump if the joint isn't close to its starting position.

From the repo on the Mac, for channel 4:

    ssh pi@patch 'timeout -s TERM 18 python3 -I - 4 large' < tools/joint_test.py

Servo power goes off when it finishes, hits an error, is interrupted or runs too long.
"""
import os, signal, subprocess, sys, time

RELAY, WIGGLE, SPEED = 27, 36, 2          # speed 2 = 50 us per second
MAX_MOVE = 240                            # largest step between positions, in us
KNEES, UPPERS = (4, 0, 12, 8), (5, 1, 13, 9)
SHOULDERS = {6: -1, 2: 1, 14: 1, 10: -1}  # which way the pulse changes to swing the leg outwards
SET_TARGET, SET_SPEED, GET_POSITION, GET_ERRORS = 0x04, 0x07, 0x10, 0x21
# channel: (starting position, config min, config max), all in us. Starts were measured on
# 2026-12-31: knees fully folded, upper legs level with the body, shoulders with the leg vertical.
JOINTS = {4: (540, 540, 1936), 5: (1727.75, 672, 1936), 6: (1259, 896, 1760),
          0: (1916, 592, 1916), 1: (828.75, 672, 1936), 2: (1337.75, 896, 1760),
          12: (544, 544, 1936), 13: (1736.75, 672, 1936), 14: (1243.25, 896, 1760),
          8: (1928, 592, 1928), 9: (855.75, 672, 1936), 10: (1215.25, 896, 1760)}

def send(port, *cmd):
    port.write(bytes((0xAA, 0x0C) + cmd)); port.flush()

def ask(port, *cmd):
    send(port, *cmd)
    d = port.read(2)
    if len(d) != 2:
        raise RuntimeError("no reply from Maestro")
    return d[0] | d[1] << 8

def put(port, command, ch, value):
    send(port, command, ch, value & 0x7F, value >> 7 & 0x7F)

def active(port):
    return {ch for ch in range(18) if ask(port, GET_POSITION, ch) != 0}

def stop(signum, frame):
    raise SystemExit(f"stopped by signal {signum}")

def play(GPIO, port, steps, speed, settle=0):
    """Send each step's targets together: steps are ({channel: us}, seconds to hold)."""
    at, started = {}, set()
    for targets, _ in steps:
        for ch, us in targets.items():
            low, high = JOINTS[ch][1:]
            if not low <= us <= high:
                raise SystemExit(f"REFUSED: channel {ch} at {us} is outside {low}-{high}")
            if abs(us - at.get(ch, us)) > MAX_MOVE:
                raise SystemExit(f"REFUSED: channel {ch} move too large")
            at[ch] = us
    for s in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT, signal.SIGALRM):
        signal.signal(s, stop)
    if active(port):
        raise SystemExit("REFUSED: a channel is already active")
    GPIO.setwarnings(False); GPIO.setmode(GPIO.BCM)
    GPIO.setup(RELAY, GPIO.OUT, initial=GPIO.LOW)
    signal.alarm(int(settle + sum(hold for _, hold in steps)) + 6)
    try:
        for ch in at:
            put(port, SET_SPEED, ch, speed)
        GPIO.output(RELAY, GPIO.HIGH)
        time.sleep(settle)
        for targets, hold in steps:
            for ch, us in targets.items():
                put(port, SET_TARGET, ch, round(us * 4))
            started |= set(targets)
            # check while the joints move: on the robot this takes about 0.5 s
            arrived = time.monotonic() + hold
            on = active(port)
            if on - set(at):
                raise SystemExit("CUT: another channel became active")
            if started - on:
                raise SystemExit(f"CUT: channels {sorted(started - on)} switched off. Power dip?")
            time.sleep(max(0, arrived - time.monotonic()))
            print({ch: ask(port, GET_POSITION, ch) / 4 for ch in targets}, flush=True)
    finally:
        GPIO.output(RELAY, GPIO.LOW)      # power off first, whatever happened
        signal.alarm(0)
        GPIO.cleanup(RELAY)
        for ch in at:
            put(port, SET_TARGET, ch, 0)
        for ch in at:
            put(port, SET_SPEED, ch, 0)

def away(ch, distance):
    """A position this far from the start, towards the middle of the range."""
    start, low, high = JOINTS[ch]
    return start + (distance if start < (low + high) / 2 else -distance)

def run(GPIO, port, ch, pause=1.2, wiggle=WIGGLE, speed=SPEED):
    if not 0 < wiggle <= 120:
        raise SystemExit("REFUSED: move too large")
    start = JOINTS[ch][0]
    steps = [({ch: us}, pause) for us in (start, away(ch, wiggle)) * 2 + (start,)]
    play(GPIO, port, steps, speed, settle=pause / 2)

def outwards(ch, distance):
    return JOINTS[ch][0] + SHOULDERS[ch] * distance

def run_together(GPIO, port, channels, distances, scale, move=away, rest=0):
    """Move the channels away from their starting positions and back together, once per distance."""
    home = {ch: JOINTS[ch][0] for ch in channels}
    steps = [({ch: us}, 0.5 * scale) for ch, us in home.items()]     # power up one at a time
    if rest:
        steps.append((home, rest * scale))                           # everything on, holding still
    for distance in distances:
        hold = (distance / 100 + 0.4) * scale                        # speed 4 = 100 us per second
        steps += [({ch: move(ch, distance) for ch in channels}, hold), (home, hold)]
    play(GPIO, port, steps, speed=4, settle=0.6 * scale)

def run_knees(GPIO, port, scale=1):
    run_together(GPIO, port, KNEES, (110, 220), scale)      # about 15 then 30 degrees

def run_uppers(GPIO, port, scale=1):
    run_together(GPIO, port, UPPERS, (75, 150), scale)      # about 10 then 20 degrees

def run_shoulders(GPIO, port, scale=1):
    run_together(GPIO, port, SHOULDERS, (75, 150), scale, move=outwards)

def run_all(GPIO, port, scale=1):
    """All twelve: shoulders out, upper legs down and knees open, by the same amount together."""
    run_together(GPIO, port, (*SHOULDERS, *UPPERS, *KNEES), (75, 150), scale, rest=1.5,
                 move=lambda ch, d: (outwards if ch in SHOULDERS else away)(ch, d))

if __name__ == "__main__":
    what = sys.argv[1]
    import RPi.GPIO as GPIO, serial
    port = serial.Serial("/dev/ttyS0", 115200, timeout=0.5, write_timeout=1, exclusive=True)
    port.reset_input_buffer()
    # independent backstop: releases the relay if this process dies, or after about 27 seconds
    subprocess.Popen(["sh", "-c", f"i=0; while kill -0 {os.getpid()} 2>/dev/null && [ $i -lt 27 ]; do sleep 1; i=$((i+1)); done; raspi-gpio set 27 ip pd"], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if what == "knees":
        run_knees(GPIO, port)
    elif what == "uppers":
        run_uppers(GPIO, port)
    elif what == "shoulders":
        run_shoulders(GPIO, port)
    elif what == "all":
        run_all(GPIO, port)
    elif sys.argv[2:] == ["large"]:
        run(GPIO, port, int(what), pause=1.5, wiggle=110, speed=4)   # ~15 deg at 100 us per second
    else:
        run(GPIO, port, int(what))
    print("done; errors:", ask(port, GET_ERRORS), "active channels:", sorted(active(port)))
