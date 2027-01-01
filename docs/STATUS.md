# Status

Last updated 2026-12-31.

Development stopped in 2023, partway through moving the app to a newer version of
Textual, its terminal interface library. It restarted in December 2026.
**The app's recent changes have only been tested in the simulator, not on the robot.**

## Branches

| Branch | Contents |
|---|---|
| `main` | Last commit from February 2023 |
| `wip/textual-port-snapshot` | Uncommitted work found on the Pi, saved as it was. The Pi has this checked out, so it has **no working travel limits**. |
| `feature/sim-and-servo-limits` | Builds on the snapshot: travel limits, simulator, tests and these docs |

## Working in the simulator

- The app starts with all 12 servos loaded and switched off.
- Travel limits apply to single and multiple moves, and "off" stays off.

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

Not tried yet: any weight on the legs, which will draw much more current.

## Known problems

Fix these before using the robot:

1. **A servo can jump when started from off.** Off reads as 0 µs, so the first step
   in µs mode sends the servo to its minimum position.
2. **Servos can't be selected or moved by keyboard.** The keys belong to the `ServoMap`
   widget, which never gets keyboard focus. Fix problem 1 first, since this
   makes it possible to move the robot again.
3. **The app can hang at startup** if the Maestro doesn't answer, because `config.yml`
   sets no serial timeout.
4. **Most travel limits haven't been checked** against the robot's actual legs. Only the folded end of
   each knee has.
5. **Home angles in the servo config are wrong.** Left and right joints turn in opposite directions,
   but the config gives both sides the same angles. See
   [CALIBRATION-NOTES.md](CALIBRATION-NOTES.md).

Unfinished features:

6. **Angle mode does nothing**, although it's the default. It always reads 123.4°.
   The two calibration points per servo are still placeholders.
7. **Shoulder angles look wrong** (C, F, I and L): maximum 0°, minimum 42.05°, home 100°.
8. **Home Servos and Save Config aren't connected.** An old Save is in
   `spotbot/spotbot.orig.py`; the old Home was never more than a menu entry there.
9. **Load Config, Speed, Acceleration and Sequence** are menu entries with no code.
10. **Poses:** `pose_config.yml` is named in the config, but nothing reads it and it doesn't exist.

## Next steps

1. Make starting a servo from off safe, in the simulator: up and down do nothing until a
   confirmed "home" action starts it. Home should use a recorded position in µs for each
   servo, not the config's home angles.
2. Fix keyboard control and the startup hang, in the simulator.
3. With someone at the robot, measure a second known angle for each joint, such as the knee at 90°, to
   convert degrees to µs.
   **Start here next time:** make a version of `tools/jog.py` that powers a whole leg, with up and down for
   the upper leg, left and right for the knee, and small or large steps. Use it to set a standing pose on
   the front left leg, mirror that to the others, then stand up and sit down slowly with the body propped up.
4. Finish angle mode, homing and saving, then start on poses and walking.

## To do: reprogram the Maestro

Each Maestro channel can store its own minimum and maximum, which override anything this app sends.
**Channel 12 (rear left knee) stops at 544 µs.** It was sent 535 and wouldn't go lower.

1. Connect the Maestro to a Windows or Linux computer by USB, **with servo power off**, and open
   Pololu's Maestro Control Center.
2. Save a copy of its current settings to a file first.
3. Write down the stored minimum, maximum and startup behaviour of all 12 channels, since others may
   have limits like this too. Startup should be "off" for every channel.
4. Lower channel 12's minimum, to about 500.
5. Find that knee's folded position again with `tools/jog.py`, then update `servo_config.yml`,
   `tools/joint_test.py` and the calibration notes.

## Cleanup

Old versions and experiments were removed on 2026-12-31. They're all still in the
`wip/textual-port-snapshot` branch, so keep that branch or merge it before deleting it.

`spotbot/spotbot.orig.py` is unused too, but stays until Save Config is ported from it.
