"""Move ONE joint of the real robot by about 5 degrees, or 15 with "large".

THIS SWITCHES ON SERVO POWER AND MOVES THE ROBOT. Only run it with someone beside the robot
who has agreed to this move, the body propped up, and the leg folded in its lying-down pose.
The first move can be a quick jump if the joint isn't close to its starting position.

From the repo on the Mac, for channel 4:

    ssh pi@patch 'timeout -s TERM 14 python3 -I - 4 large' < tools/joint_test.py

Servo power goes off when it finishes, hits an error, is interrupted or runs too long.
"""
import signal, subprocess, sys, time

RELAY, WIGGLE, SPEED = 27, 36, 2          # speed 2 = 50 us per second
SET_TARGET, SET_SPEED, GET_POSITION, GET_ERRORS = 0x04, 0x07, 0x10, 0x21
# channel: (starting position, config min, config max), all in us. Starts are the recorded down
# pose, except 12: that was recorded at 560, below its limit.
JOINTS = {4: (640, 592, 1936), 5: (1772.75, 672, 1936), 6: (1269, 896, 1760),
          0: (1936, 592, 1936), 1: (843.75, 672, 1936), 2: (1232.75, 896, 1760),
          12: (600, 592, 1936), 13: (1696.75, 672, 1936), 14: (1168.25, 896, 1760),
          8: (1933.75, 592, 1936), 9: (890.75, 672, 1936), 10: (1295.25, 896, 1760)}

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

def others(port, ch):
    return [c for c in range(18) if c != ch and ask(port, GET_POSITION, c) != 0]

def stop(signum, frame):
    raise SystemExit(f"stopped by signal {signum}")

def run(GPIO, port, ch, pause=1.2, wiggle=WIGGLE, speed=SPEED):
    if not 0 < wiggle <= 120:
        raise SystemExit("REFUSED: move too large")
    down, low, high = JOINTS[ch]
    if not low <= down <= high:
        raise SystemExit(f"REFUSED: {down} is outside {low}-{high}")
    away = down + (wiggle if down < (low + high) / 2 else -wiggle)   # towards mid-travel
    for s in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT, signal.SIGALRM):
        signal.signal(s, stop)
    if others(port, None):
        raise SystemExit("REFUSED: a channel is already active")
    GPIO.setwarnings(False); GPIO.setmode(GPIO.BCM)
    GPIO.setup(RELAY, GPIO.OUT, initial=GPIO.LOW)
    signal.alarm(12)
    try:
        put(port, SET_SPEED, ch, speed)
        GPIO.output(RELAY, GPIO.HIGH)
        time.sleep(pause / 2)
        for target in (down, away, down, away, down):
            put(port, SET_TARGET, ch, round(target * 4))
            time.sleep(pause)
            if others(port, ch):
                raise SystemExit("CUT: another channel became active")
            print(f"channel {ch}: {ask(port, GET_POSITION, ch) / 4} us", flush=True)
    finally:
        GPIO.output(RELAY, GPIO.LOW)      # power off first, whatever happened
        signal.alarm(0)
        GPIO.cleanup(RELAY)
        put(port, SET_TARGET, ch, 0)
        put(port, SET_SPEED, ch, 0)

if __name__ == "__main__":
    channel = int(sys.argv[1])
    import RPi.GPIO as GPIO, serial
    port = serial.Serial("/dev/ttyS0", 115200, timeout=0.5, write_timeout=1, exclusive=True)
    port.reset_input_buffer()
    # independent backstop: releases the relay even if this process dies
    subprocess.Popen(["sh", "-c", "sleep 15; raspi-gpio set 27 ip pd"], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if sys.argv[2:] == ["large"]:
        run(GPIO, port, channel, pause=1.5, wiggle=110, speed=4)   # ~15 deg at 100 us per second
    else:
        run(GPIO, port, channel)
    print("done; errors:", ask(port, GET_ERRORS), "active channels:", others(port, None))
