# spotbot

A terminal app for controlling "patch", a four-legged robot with 12 servos.
It moves individual servos, and calibrates all of them together in four key poses.
A separate script sits, stands and lies down. Walking is not written yet.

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

## Set up and run

This needs [uv](https://docs.astral.sh/uv/), and Python 3.10 or later. `RPi.GPIO` is only installed on the
Pi, because test mode doesn't need it.

```sh
uv sync                   # install everything
uv run spotbot -t         # run the app in test mode
uv run spotbot -t --calibrate   # open the calibration screen directly
uv run pytest             # run the tests
```

Run these from the top of the repo, because the config files are found relative to it.

## Keys

| Key | Action |
|---|---|
| `.` | Main menu |
| `\` | Turn servo power on (asks first) or off |
| `q` | Quit (asks first) |
| `A`–`L` | Select a servo |
| `m` | Select several servos at once |
| `=` | Start the selected servos, or all of them, at Resting (asks first) |
| Up / Down | Move the selected servos. A servo that is off doesn't move. |
| `0` | Switch the selected servos off |

Servos can jump as they start, so fold the legs into the Resting pose first.

## Calibrating

Do this after a repair, or when a leg looks off. Prop the body up so the legs hang free with full
travel, and fold them into Resting. Then press `.` and `C`.

1. `Enter` turns servo power on and holds Resting.
2. Choose a joint with the arrow keys and adjust it with `+` and `-` until it matches the
   description. `+` always increases the joint's angle. `s` changes the step: 5, 20 or 1 µs.
3. `Enter` saves every joint and moves to the next pose: Resting, Shins down, Tall, Wide. `p` goes to
   any pose.
4. Afterwards, `l` checks how far each upper leg can swing forwards with its shin folded, before the foot
   hits the shoulder. The leg moves slowly, and **any key stops it**. Leave a gap of 2-3 mm, then press
   `Enter` to save. All other limits are calculated from the poses.
   Everywhere in the app, an upper leg can't pass this limit until its knee is 45° open, and the knee can't
   fold while the upper leg is past it.
5. `q` returns to Resting and turns servo power off.

**Space cuts servo power at once,** whatever is on screen. The legs then drop. Power also goes off if the
Maestro stops answering, a servo switches off, the connection is lost, or no key is pressed for 10
minutes.

- **`(set)`:** never measured here, so the joint stops about 10° short. Bring it into place yourself.
- **`(check)`:** worked out after a repair, so look at it closely.
- **`(stop)`:** the Maestro's own stored limit stops it here.
- **After a repair:** choose the joint and press `r` before turning power on. Put a repaired knee about
  20° open first. After the first save, the app offers to shift that joint's other positions to match.
  The mark stays, even after quitting, until you accept the shift, measure all its positions again or
  press `r` again.

Calibrating on the robot changes `pose_config.yml` and `servo_config.yml` **on the Pi**. Copy them to
the Mac afterwards, then check and commit them:

```sh
scp 'pi@patch:src/spotbot/{pose,servo}_config.yml' .
git diff                  # do the changes look right?
uv run pytest && git commit -am "Calibrate the robot"
```

## Sitting and standing

```sh
uv run python tools/sit_stand.py -t     # simulator
uv run python tools/sit_stand.py        # the real robot
```

Fold the legs into Resting first. `Enter` starts the next move: sit, stand, lie down, and round again.
While it's standing, `b` moves the body in every direction with the feet planted, and `f` leans over and lifts
one foot, a different one each time.
`1` to `5` set the speed of the next move, from slow to fast; it starts at 2.
**Space cuts servo power at once, and the robot drops.** `q` lies down first, then cuts the power. So does
leaving it for 10 minutes.

Before power comes on, the script checks every move against the travel limits, the foot-to-shoulder limit, the
gap between front and rear legs, the floor and the robot's balance. It assumes the weight is midway between
the hips. **The first time, prop the body up so the legs hang free.** Then try it on the floor, ready to
catch it.

## Configuration

- `config.yml`: controller type, serial port, relay pin and the names of the other config files.
- `pose_config.yml`: joint positions measured on the robot, and which travel limits have been checked.
- `servo_config.yml`: each servo's channel, travel limits (`min_us`, `max_us`) and angles.

The driver keeps every position within `min_us` and `max_us`. A position of 0 means
"stop driving this servo" and is always allowed.

## Code

| Path | Purpose |
|---|---|
| `spotbot/spotbot.py` | Starts the app: settings and hardware connection |
| `spotbot/screens/` | The main screen, menu and questions |
| `spotbot/Widgets/servo_table.py` | The servo table |
| `spotbot/bank.py` | The rules for powering, starting and moving servos |
| `spotbot/screens/calibrate.py` | The calibration screen |
| `spotbot/calibration/` | Calibration without the screen: joints, poses, results, and the session with its safety rules |
| `spotbot/geometry.py` | Where the parts of a leg are, from its joint angles, and back |
| `spotbot/collision.py` | How close the front and rear legs on one side are |
| `spotbot/motion.py` | Sitting, standing and lying down with the feet planted |
| `spotbot/watchdog.py` | Turns servo power off if the app dies |
| `spotbot/points.py` | Joint positions measured on the robot |
| `spotbot/Servos.py` | One servo, its settings and its angles |
| `spotbot/Servo/servo_maestro.py` | Maestro driver, including the travel limits |
| `spotbot/simulation.py` | Simulated Maestro and relay for test mode |
| `spotbot/GPIO.py` | The real relay |
| `spotbot/file_utils.py`, `spotbot/files.py` | Load, check and safely save the config files |
| `tools/joint_test.py` | Moves one joint, or all four knees, upper legs or shoulders, **of the real robot**, with safety checks |
| `tools/sit_stand.py` | Sits, stands and lies down, **on the real robot** unless `-t` is given |
| `tests/` | Automated tests |
