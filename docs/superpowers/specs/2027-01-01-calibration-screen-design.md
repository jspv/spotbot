# Calibration screen, on an updated app: design

Status: approved by the owner on 2027-01-01.

## Why

Calibration will be needed regularly, usually because **something was repaired or looks off**. Doing it
one servo at a time with `tools/jog.py` is slow, and the numbers end up in a script instead of the app.

The owner wants one screen in the app: pick a key position, adjust every servo involved until it looks
right, snap them all, and go on to the next. The results must support later motion, including walking.

The owner also asked for current packages, accepting some rework, and for uv instead of poetry. The screen
should be written once, so that comes first.

## Goals

- Check and fix: the robot goes to a saved pose, and the owner adjusts only what's wrong.
- Two or more known angles for every joint, so the software can work in degrees.
- Safe travel limits for every joint, measured on the robot.
- Everything can be tried in the simulator (`-t`).

**Success:** after refitting one servo horn, the owner can correct that joint in every pose and its limits
without editing a file or running a separate command for each servo.

**Not in this project:** standing up or walking; updating the Pi's operating system; reprogramming the Maestro; a general check for legs hitting each other. That check is the next project
and needs the angles measured here. Until it exists, this screen only moves along the fixed routes below.

**It would be a failure if** it pressed a leg into a stop, moved a servo the owner didn't expect, lost good
numbers, or needed a code change to fold a joint slightly further.

## Constraints

- A Pi Zero 2 W (32-bit, 474 MB of memory), used over SSH from a Mac. It has Python 3.10 now, and would have
  3.13 after the planned system update. Both must work.
- The Maestro gives no position feedback. It reports what it was told, or its own stored limit if that is
  tighter. Channel 12 stops at 544 µs for this reason.
- The first command to a servo that is off moves it at full speed, so it must start near its real position.
- Reading all 18 channels takes about 0.53 s. This must not freeze the screen.
- The body is propped up, high enough for every leg to move through its full range.

## Approaches

| | Trade-off |
|---|---|
| **A. New screen in spotbot. Chosen by the owner.** | One app with shared settings, limits and simulator. Needs the app updated first. |
| B. Separate calibration app | Faster start, but two apps to maintain, and not "within the app". |
| C. Extend `tools/jog.py` | Least work, but plain text, with its own copy of the numbers. |

For the update, the choice was between patching the old interface and rebuilding it. A trial with Textual
8.2.8 showed that the config, driver and simulator code still load, but the custom menus, pop-ups and key
handling fail on removed internals. Rebuilding those with Textual's own parts is the better value.

## Step 1: update the app

1. **uv:** a standard `pyproject.toml` with `uv.lock`. Remove poetry's files and settings, and `unbored`,
   which nothing uses. `uv run spotbot` replaces `runspot.py`. `RPi.GPIO` installs only on the Pi.
2. **Packages:** current versions of everything, with tests passing on Python 3.10 and 3.13.
3. **Interface:** rebuild the main screen, menus and pop-ups with Textual's own. Keep the layout, keys and
   menu wording familiar. Unfinished menu entries stay, shown as unavailable. Servos can be selected and
   moved by keyboard again.
4. **Starting from off:** because that makes moving the robot possible again, the main screen must not move a
   servo that is off. It can only be started at its saved Resting position, after a confirmation.
5. **On the Pi:** pack the old `~/src/spotbot`, including files git ignores, into one dated archive in the home
   folder. Check that the archive is complete, then install the new version in the same `~/src/spotbot` folder.
   The owner says Textual ran fine there before, so a quick check of startup time, key response and memory is
   enough, with servo power off.

`spotbot.orig.py` is removed once Save works, as planned in `docs/STATUS.md`.

## Step 2: the calibration screen

The rest of this document.

## Angles

The same meaning on all four legs. Left and right are mirrored in µs, and two measured points per joint
take care of that.

| Joint | 0° | 90° | 180° |
|---|---|---|---|
| Knee | Lower leg parallel to upper; fully folded should be close to this | Square | Straight |
| Upper leg | Level, knee pointing backwards | Straight down | Level, pointing forwards |
| Shoulder | | Leg vertical | (120° is 30° outwards, 75° is 15° inwards) |

**Measured points.** Each joint has a few, saved once and shared by every pose that uses them:

| Joint | Points | Used for the degree scale |
|---|---|---|
| Knee | Folded, 90°, 180° | 90° and 180°, because both can be checked with a plumb line |
| Upper leg | 0°, 90° | Both |
| Shoulder | 90°, 120° | Both |

Folded is a stop, not an exact angle, so the app works out its angle. If that isn't within 10° of 0°, it
says so. Adjusting a joint in one pose changes that point everywhere it's used, and the screen shows which
other poses that affects.

The edge of the upper leg's casing is the reference. The real line from hip to knee pivot is 15.7° away from
it (pivot offsets of 107 mm and 30 mm). Later motion code must allow for that; calibration doesn't.

## Poses

| Pose | Upper legs | Knees | Shoulders | Check with |
|---|---|---|---|---|
| 1. Resting | 0° | Folded | 90° | Level; knees as folded as they go without pressing |
| 2. Shins down | 0° | 90° | 90° | Level and plumb line |
| 3. Tall | 90° | 180° | 90° | Plumb line |
| 4. Wide | 0° | Folded | 120° | A 30° cut-out |

"Upper legs down with knees square" is never used for the rear legs: the rear feet would come within about 2 cm of
the front legs.

Resting uses the positions measured on 2026-12-31, in `docs/CALIBRATION-NOTES.md`. The others start from
predictions: the resting position plus 7.16 µs per degree (the average of the owner's 2022 servo table), in
the directions recorded in the notes. Each joint stops 10° short of an unmeasured prediction, and the owner
brings it the rest of the way, to at most 15° past the prediction. Variation between servos accounts for
about 6°.

**Routes.** Poses are only reached through their neighbours, in the order Resting, Shins down, Tall, and
Resting, Wide. Between Shins down and Tall, upper legs and knees turn together at the same rate, which
keeps the shins vertical and the legs on each side apart. Moves are slow, about 15° per second.

## The screen

Opened from the main menu (replacing the unused "Toggle Config Mode") or with `--calibrate`.

```
 Calibrate   Pose 1 of 4: RESTING                 SERVOS ON
 Upper legs level. Knees folded, not pressing. Legs vertical from the front.

              Knee         Upper leg    Shoulder
 Front left   540          1727.75      1259
 Front right  1916         828.75       1337.75
 Rear left    544 (stop)   1736.75     [1243.25 > 1258.25]
 Rear right   1928         855.75       1215.25

 arrows: choose joint   +/-: adjust   s: step size   r: mark repaired
 Enter: snap + next pose   p: choose pose   l: limits   Space: CUT POWER   q: quit
```

- `+` increases the joint's angle and `-` decreases it. Steps are 1, 5 or 20 µs (about 0.1°, 0.7° and 3°).
- A changed joint shows its saved and new values. `(stop)` means the Maestro won't go further.
- **Snap** saves what the Maestro reports, not what was sent. It writes the files straight away.
- Leaving a pose with unsaved changes asks whether to snap or discard them.

### A session

1. The owner folds the legs into the resting pose, marks any repaired joints, and confirms power on.
2. Servos start one at a time: shoulders, upper legs, knees. Knees start 3° open and then close slowly, so
   they never power on pressed shut. A repaired knee starts 20° open, because a horn
   refitted one tooth over is about 14° out; the owner holds it open to match. Repaired upper legs and
   shoulders rest away from any stop, so they start at their saved position and may jump by up to a tooth.
   The app warns about this.
3. The owner checks each pose, adjusts, and snaps.
4. Quitting returns to Resting by the same route, then cuts power.

### Repaired joints

A refitted horn shifts every position by about the same amount. After the first snap of a repaired joint,
the app offers to shift its other points and its limits by that amount. Shifted values are marked "check"
until each is snapped.

If a joint would need to go outside 500 to 2000 µs, the app stops and says the horn is probably a tooth out,
and which way to refit it. Refitting is the right repair: it keeps the joint clear of the servo's own ends.

### Limits

After the poses, the app works out limits from the measured angles:

| Joint | Range | How each end is checked |
|---|---|---|
| Knee | Folded to 170° | Folded is already measured in Resting. From Tall, the knee moves only from 180° to 170°. |
| Front upper legs | 0° to 135° (45° forward of straight down) | From Resting, shin folded, then again with the knee 45° open |
| Rear upper legs | 0° to 135° | From Resting, with the front legs first moved straight down, shins pointing forwards. Also twice, like the front legs |
| Shoulder | 75° to 120° | From Resting, and inwards also from Tall; the tighter result is kept |

The front legs move out of the way because a folded rear leg swung forward would reach about 14 cm, and a
resting front leg starts about 10 cm from the rear hip. No check sweeps a knee through 90° with the upper
legs down. These distances come from the SpotMicroESP32 drawings (hips 207.5 mm apart), and the owner's
shoulder parts differ, so the first run of each check is done slowly with the owner watching.

**Changed on 2027-01-01, after the first calibration.** With the shin folded, the foot hits the shoulder;
with the knee 45° open it doesn't. Upper legs therefore have a second limit that applies until the knee is
45° open, and the knee can't fold past 45° while the upper leg is beyond it (`spotbot/folding.py`). By the
same drawings, a rear foot with its knee 45° open stays at least 7 cm from the front hips. At 90° it could
come within 1 cm.

This is as far as walking should need, not as far as the joint can go. The owner picks one joint; it moves
slowly towards the limit while the rest hold. **Any key stops it there.** They back off if it touched, then
snap. Limits are saved as whole µs, rounded towards the safe side. Unchecked limits stay marked as such.

Calibration itself sometimes has to pass a limit: Tall needs 180°, and a knee may need to fold a little
further than last time. So on this screen a joint may go 5° past its saved point or limit, or 20° if marked
repaired, and never outside 500 to 2000 µs. Everywhere else in the app, the limits hold.

## Safety

- A pose can be held as long as the owner likes.
- Space cuts power at once, at any moment, including during a move.
- Power is also cut on quitting, an error, a lost connection, a servo switching itself off, an unexpected
  active channel, or no reply from the Maestro. The relay goes off first, then every channel is set to off.
- After 10 minutes without a key, a warning shows for 30 seconds, then power is cut.
- A separate small process releases the relay if the app dies.
- After a cut, the legs are limp, so the session restarts from step 1.

## Saved data

- `pose_config.yml`: the poses, and for each joint's measured points the µs, the date measured, and whether
  it still needs checking. The app already has a setting and an option for this file, but nothing reads it.
- `servo_config.yml`: limits, plus the two angle points that are placeholders today. Angle points
  keep quarter µs.
- Saving keeps the previous version as a backup, and a failed save never damages the current file.

Files are written on the Pi, which can't push to GitHub. They are copied to the Mac and committed there.

## Also needed

- Serial timeout of 0.5 s instead of none, so a silent Maestro gives an error and not a hang.
- Saving the servo config, and converting between degrees and µs in `Servo`.
- The simulated relay and Maestro need the extra functions this uses, including a stored limit like channel 12's.
- The Pi runs an older branch. The owner has agreed to archive it and use the same folder for the new version.

`tools/jog.py` and `tools/joint_test.py` stay until the owner has calibrated the robot with this screen.
The test that compares their limits with `servo_config.yml` must not block a new calibration.

## Testing

Written test-first, in the simulator: each route, start order, every way power is cut, limits including the
5°, 15° and 20° allowances, snap using reported positions, the repair shift, and failed saves.

Then on the robot, with the owner present and agreeing to each stage: power on and hold Resting; one
adjustment and snap; each new pose; then limits, one joint at a time.

## Left to the builder

Layout details, colours, file structure, how the checks run without freezing the screen, and how moves are
split into steps, as long as the shins stay within about 5° of vertical between Shins down and Tall.
