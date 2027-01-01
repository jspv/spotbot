# Status

Last updated 2027-01-01.

Development stopped in 2023 and restarted in December 2026. The app now uses uv and current packages, with
a rebuilt interface. **It is installed on the Pi, and has calibrated the robot.**

## Branches

| Branch | Contents |
|---|---|
| `main` | Last commit from February 2023 |
| `wip/textual-port-snapshot` | Uncommitted work found on the Pi, saved as it was. It has **no working travel limits**. |
| `feature/sim-and-servo-limits` | Builds on the snapshot: travel limits, simulator, tests and these docs |
| `feature/app-update` | Builds on that: uv, current packages and the rebuilt interface |
| `feature/calibration-screen` | Builds on that: the calibration screen. **The Pi runs this.** |
| `feature/sit-stand` | Builds on that: leg geometry, leg-collision check, and the sit and stand script. **Works on the robot, on the floor, up to full speed.** |

## Working in the simulator

- The app starts with all 12 servos loaded and switched off.
- Travel limits apply to single and multiple moves, and "off" stays off.
- Servos are selected and moved by keyboard or mouse.
- A servo that is off can only be started at its measured Resting position, after a question.
- Turning power on first makes sure every servo is off. Power goes off on quitting, an error or a silent Maestro.
- Save Config works, and keeps the previous version.
- The calibration screen goes through all four poses, saves them and handles repairs. It also
  measures how far each upper leg can swing with its shin folded.
- An upper leg can't swing far forward unless its knee is at least 45° open, so the foot misses the shoulder.
- Servo power goes off if the app crashes, is killed or loses its connection.

## Checked on the robot, 2026-12-31

- The Maestro answers over serial, with no errors and every channel off at startup.
- The relay works, and is wired so that servo power is off unless the Pi turns it on.
- All 12 servos move, one at a time, using `tools/joint_test.py`. The joint names are now correct.
- All four knees move together and in sync, from folded positions measured on the robot. The body was
  propped up, with no weight on the legs.
- All four upper legs, and then all four shoulders, move together the same way, within about 20° of
  their reference positions.
- **Every joint has a reference position measured on the robot:** knees fully folded, upper legs level
  with the body, shoulders with the leg vertical. See [CALIBRATION-NOTES.md](CALIBRATION-NOTES.md).
- **All 12 joints move together and in sync,** by about 10° and then 20°, using `tools/joint_test.py` with
  `all`. No servo dropped out and the Pi didn't restart, although they share a power supply.

Since then, the robot has carried its own weight: see below.

## Checked on the robot, 2027-01-01

- **First full calibration, done on the calibration screen:** all 12 joints in all four poses, and the
  shin-folded limit of each upper leg. Space cut live servo power at once.

- **First sit, stand and lie down,** with `tools/sit_stand.py`, propped up and then on the floor.
- **The full sit, leaning forward to stand, and the higher stand,** on the floor at speed 5, the fastest. The
  shared power supply coped.

- **Lifting each foot in turn,** on the floor at speed 4. It worked once, then the robot fell over backwards.
- All of this was on corded power, **without a battery.** A battery will add weight and move the balance, so
  start again slowly once it's fitted.

## Checked on the Pi with servo power off, 2027-01-01

- The app starts in about 10 s over SSH and uses about 25 MB of memory.
- With the simulator, the calibration screen uses about 5% of the processor while holding and 15% while
  moving, and updates the servos 20 times a second. Cutting power takes under 1 ms.
- With the real Maestro, every servo reads off and the relay stays off. The relay pin is released on
  quitting, and within half a second of the app being killed.

## Known problems

1. **In the app, nothing stops two legs hitting each other.** `spotbot/collision.py` can tell, but only
   `tools/sit_stand.py` uses it. Each joint has its own limits, and each upper leg is linked
   to its knee, but a rear foot can still reach a front leg.
2. **Degree mode hasn't been tried on the robot.** Every joint now has the two angles it needs.
3. **Home angles in the servo config are wrong,** and nothing uses them. Left and right joints turn in
   opposite directions, but the config gives both sides the same angles. Shoulder angles (C, F, I and L) look
   wrong too: maximum 0°, minimum 42.05°, home 100°.
4. **Load Config, Speed, Acceleration and Sequence** are in the menu but not available.

## Next steps

1. Tune the balance. After momentum was limited, all four feet lifted every time, five rounds in the last run. But
   the body tour (`b`) still sits the robot back on its rear, even at speed 2, and then it recovers.
   The tour goes 30 mm back, where the plan expects 62 mm of margin, or about 49 after momentum. So the weight
   probably acts well behind the middle of the body, from where it is, rear legs giving under load, or both.
   The owner also thinks it leans more than it needs to.
   - Measure it: kitchen scales under the front and rear feet while standing.
   - Idea from the owner: a motion sensor, to find the balance point and level the body automatically.
     The board is a GY-9250 type (MPU-92/65), not fitted yet. Its chip may really be an MPU-6500, which has no
     compass; balance doesn't need one. Plan: the Pi's normal I2C (GPIO 2 and 3), 3.3 V, address 0x68.
     Register 0x75 says which chip it is: 0x71 is a 9250, 0x73 a 9255, 0x70 a 6500, 0x7C a 6555.
     The BNO055 samples in `~/src/gyro` are for a different sensor.
2. Use the leg-collision check in the app.
3. Then walking.

## To do: reprogram the Maestro

Each Maestro channel can store its own minimum and maximum, which override anything this app sends.
**Channel 12 (rear left knee) stops at 544 µs.** It was sent 535 and wouldn't go lower.

1. Connect the Maestro to a Windows or Linux computer by USB, **with servo power off**, and open
   Pololu's Maestro Control Center.
2. Save a copy of its current settings to a file first.
3. Write down the stored minimum, maximum and startup behaviour of all 12 channels, since others may
   have limits like this too. Startup should be "off" for every channel.
4. Lower channel 12's minimum, to about 500.
5. Find that knee's folded position again on the calibration screen.

## Cleanup

Old versions and experiments were removed on 2026-12-31. They're all still in the
`wip/textual-port-snapshot` branch, so keep that branch or merge it before deleting it.
