# spotbot

A terminal app for controlling "patch", a four-legged robot with 12 servos.
It currently moves and calibrates individual servos. Poses and walking are not
written yet.

See [docs/STATUS.md](docs/STATUS.md) for what works, what doesn't and what's next.

## Safety

**Without `-t`, this app controls the real robot.** Only run it that way when
someone is beside the robot, its legs are free to move, and they can cut the power.

Use test mode (`-t`) for everything else. It simulates the servo controller and
relay, and opens no serial port or GPIO.

## Hardware

| Part | Details |
|---|---|
| Computer | Raspberry Pi Zero 2 W, mounted in the robot |
| Servo controller | Pololu Mini Maestro 18 on `/dev/ttyS0` at 115200 baud. The VSRV=VIN jumper isn't fitted. |
| Servo power | 6 V, through an HW-482 relay on GPIO 27 (BCM numbering), active high |
| Main power | One supply feeds both the Pi and the servo converter, so unplugging it also cuts power to the Pi |
| Servos | 12, three per leg |
| Motion sensor | Sample code for a BNO055 exists on the Pi; this app doesn't use one |

The relay's middle terminal (COM) comes from the converter, and its left terminal (NO) goes to the
Maestro. The right terminal (NC) is unused. Servo power is therefore off unless the Pi turns it on.
Measured on 2026-12-31 with the relay idle: middle 6 V, left 0 V, right 6 V.
**Keep it on NO:** on NC, the servos would have power whenever the Pi wasn't driving the relay.

Each servo has a letter, used in the app and in `servo_config.yml`.
The number is its Maestro channel. Each joint was identified by moving it on the robot; see the
[calibration notes](docs/CALIBRATION-NOTES.md) for which way each one turns.

| Leg | Knee | Upper leg | Shoulder |
|---|---|---|---|
| Front left | A (4) | B (5) | C (6) |
| Rear left | D (12) | E (13) | F (14) |
| Front right | G (0) | H (1) | I (2) |
| Rear right | J (8) | K (9) | L (10) |

## Set up and run on a Mac

This needs [uv](https://docs.astral.sh/uv/). It uses Python 3.10 to match the Pi,
and leaves out `RPi.GPIO`, which test mode doesn't need.

```sh
uv venv --python 3.10 .venv
uv pip install --python .venv/bin/python 'textual[dev]==0.9.1' rich==13.0.1 \
    schema==0.7.5 pyserial==3.5 ruamel.yaml==0.17.21 importlib-metadata==4.13.0 pytest

.venv/bin/python runspot.py -t      # run the app in test mode
.venv/bin/python -m pytest          # run the tests
```

Run both from the top of the repo, because the config files are found relative to it.

## Keys

| Key | Action |
|---|---|
| `.` | Main menu |
| `\` | Turn servo power on (asks first) or off |
| `q` | Quit (asks first) |
| `m` | Select several servos at once |
| `A`–`L` | Select a servo (*broken*) |
| Up / Down | Move the selected servos (*broken*) |
| `0` | Switch the selected servos off (*broken*) |
| `=` | Home all servos (*not connected*) |

## Configuration

- `config.yml`: controller type, serial port, relay pin and the names of the other config files.
- `servo_config.yml`: each servo's channel, travel limits (`min_us`, `max_us`) and angles.

The driver keeps every position within `min_us` and `max_us`. A position of 0 means
"stop driving this servo" and is always allowed.

## Code

| Path | Purpose |
|---|---|
| `spotbot/spotbot.py` | The app: startup, key bindings and actions |
| `spotbot/Widgets/` | Servo table, menu, dialog and status bar |
| `spotbot/Servos.py` | One servo and its settings |
| `spotbot/Servo/servo_maestro.py` | Maestro driver, including the travel limits |
| `spotbot/simulation.py` | Simulated Maestro and relay for test mode |
| `spotbot/GPIO.py` | The real relay |
| `spotbot/file_utils.py` | Loads, checks and saves the config files |
| `tools/joint_test.py` | Moves one joint, or all four knees, upper legs or shoulders, **of the real robot**, with safety checks |
| `tools/jog.py` | Moves one joint **of the real robot** with the arrow keys, to find a position by eye |
| `tests/` | Automated tests |
