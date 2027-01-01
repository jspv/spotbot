# Calibration notes

This is the history up to 2026-12-31. The values in use are in `pose_config.yml` and `servo_config.yml`, and
change with each [calibration](../README.md#calibrating).

Copied from the owner's build notes, last changed June 2022. The same down pose is in their program
from that month.
**Mostly unverified;** the [robot tests](#tested-on-the-robot-2026-12-31) below take priority. Servos have been replaced and boards changed since, so check each value at
the robot before using it. Don't copy these into `servo_config.yml` until then.

All positions are in microseconds (µs). Servos turn counter-clockwise as the pulse gets longer.

## Down pose, on the current channel numbers

Recorded under "NEW BOARD". The channel numbers match `servo_config.yml`. "Old config
name" is what that file called the joint before it was corrected on 2026-12-31.

| Channel | Servo | Old config name | Down | Config limits |
|---|---|---|---|---|
| 4 | A | Front left top | 640 | 592–1936 |
| 5 | B | Front left middle | 1772.75 | 672–1936 |
| 6 | C | Front left bottom | 1269 | 896–1760 |
| 0 | G | Front right top | 1936 | 592–1936 |
| 1 | H | Front right middle | 843.75 | 672–1936 |
| 2 | I | Front right bottom | 1232.75 | 896–1760 |
| 12 | D | Rear left top | **560** | 592–1936 |
| 13 | E | Rear left middle | 1696.75 | 672–1936 |
| 14 | F | Rear left bottom | 1168.25 | 896–1760 |
| 8 | J | Rear right top | 1933.75 | 592–1936 |
| 9 | K | Rear right middle | 890.75 | 672–1936 |
| 10 | L | Rear right bottom | 1295.25 | 896–1760 |

## To check at the robot

1. **Are "top" and "bottom" swapped in the config?** In the down pose, the joints the config calls
   top sit near one end of their travel. In the older per-servo table that is the bottom joint, and
   the top (shoulder) joint sits near the middle, at about 90°. The owner's June 2022 program also
   labels channel 6 as front left top and 4 as front left bottom, and likewise on every leg.
   **Answered: yes, and now corrected.**
2. **Should home angles be mirrored?** Yes, the joints turn in opposite directions; the values are
   still to be set. The older table puts the middle joints at 120° on the left
   and 60° on the right. The config uses 120° for all four. The SpotMicroESP32 assembly guide also
   has the upper legs at 120° or 60° when standing, depending on the leg, and the lower legs at 90°.
3. **Is the minimum for D right?** Its recorded down position, 560, is below the limit of 592, so
   the app would now stop at 592. **Answered: it was too high. Now 544.**
4. **What are the safe limits for each joint,** with the legs attached?

## Converting angles to µs

The notes assume a straight line through two calibrated points, `(us0, a0)` and `(us1, a1)`:

```
degrees = a0 + (us - us0) * (a1 - a0) / (us1 - us0)
```

The sign matters: left and right joints may turn in opposite directions.

## Tested on the robot, 2026-12-31

Each joint was moved on its own by about 5° or 15° from its recorded down position, with the body
propped up. No jumps or problems were reported. These results replace the joint names in the table above.

| Channel | Joint | A higher µs moves the leg |
|---|---|---|
| 4 | Front left knee | Open |
| 5 | Front left upper leg | Up |
| 6 | Front left shoulder | Down |
| 0 | Front right knee | Closed |
| 1 | Front right upper leg | Down |
| 2 | Front right shoulder | Up |
| 12 | Rear left knee | Open |
| 13 | Rear left upper leg | Up |
| 14 | Rear left shoulder | Up |
| 8 | Rear right knee | Closed |
| 9 | Rear right upper leg | Down |
| 10 | Rear right shoulder | Down |

- **The config's "top" and "bottom" names were swapped.** What it called top is the knee, and what it
  called bottom is the shoulder. This was the same on all 12 channels.
- **Left and right are mirrored,** so home angles must be too.
- **All four knees opened and closed together,** by about 15° and then 30°, using
  `tools/joint_test.py` with `knees`. This confirmed all four knee directions.
- Channel 12 was tested from 600 µs, not its recorded 560, to stay inside its limit.
- **Front left knee:** fully folded at **540**, set by eye with `tools/jog.py`. The recorded 640 was
  about 14° short, and so was the old minimum of 592, by about 7°. The minimum is now 540.
- **Rear left knee:** fully folded at **544**, set the same way. The minimum is now 544 (was 592).
  The Maestro has a stored minimum of its own for this channel and won't go below 544.
- **Front right knee:** fully folded at **1916**, set the same way. The maximum is now 1916 (was 1936).
- **Rear right knee:** fully folded at **1928**, set the same way. The maximum is now 1928 (was 1936).
- At their old positions, both right knees pressed tight against their stops when powered on.
- **Upper legs level with the body,** set by eye with `tools/jog.py`. This is a reference pose, not a limit:

  | Channel | Upper leg | Level | Recorded in 2022 |
  |---|---|---|---|
  | 5 | Front left | 1727.75 | 1772.75 |
  | 1 | Front right | 828.75 | 843.75 |
  | 13 | Rear left | 1736.75 | 1696.75 |
  | 9 | Rear right | 855.75 | 890.75 |

- **All four upper legs swung down and back together,** by about 10° and then 20°, with `uppers`.
- **Shoulders with the leg vertical,** seen from the front, set by eye the same way:

  | Channel | Shoulder | Vertical | Recorded in 2022 |
  |---|---|---|---|
  | 6 | Front left | 1259 | 1269 |
  | 2 | Front right | 1337.75 | 1232.75 |
  | 14 | Rear left | 1243.25 | 1168.25 |
  | 10 | Rear right | 1215.25 | 1295.25 |

- Travel limits are still unverified. These tests only covered a small part of each range.

## 2027-01-01: first calibration in the app

All 12 joints were measured in all four poses. The values are in `pose_config.yml`.

- **The only contact that limits a single joint is the foot against its own shoulder,** when an upper leg
  swings forwards with its shin folded. With the knee 45° open, the foot clears it: all four legs then
  reached 135° without touching anything.
- Furthest forward with the shin folded, leaving a small gap:

  | Upper leg | µs | Angle |
  |---|---|---|
  | Front left (B) | 1004 | 102° |
  | Front right (H) | 1458 | 86° |
  | Rear left (E) | 1037 | 98° |
  | Rear right (K) | 1488 | 93° |

- Shoulders have nothing to hit within their range, folded or extended. Their limits, like the knees' and the
  upper legs' other limits, are calculated from the poses. They are as far as walking should need, not where
  the joints stop.
- The owner tightened the front left knee's folded position on purpose, from 540 to 512, about 4°.
- `tools/jog.py`, used for the 2026-12-31 positions, was removed: the calibration screen replaces it.
- In testing, Space cut live servo power at once, with the legs going limp.
