# Status

Last updated 2026-12-31.

Development stopped in 2023, partway through moving the app to a newer version of
Textual, its terminal interface library. It restarted in December 2026.
**Recent changes have only been tested in the simulator, not on the robot.**

## Branches

| Branch | Contents |
|---|---|
| `main` | Last commit from February 2023 |
| `wip/textual-port-snapshot` | Uncommitted work found on the Pi, saved as it was. The Pi has this checked out, so it has **no working travel limits**. |
| `feature/sim-and-servo-limits` | Builds on the snapshot: travel limits, simulator, tests and these docs |

## Working in the simulator

- The app starts with all 12 servos loaded and switched off.
- Travel limits apply to single and multiple moves, and "off" stays off.

## Known problems

Fix these before using the robot:

1. **A servo can jump when started from off.** Off reads as 0 µs, so the first step
   in µs mode sends the servo to its minimum position.
2. **Servos can't be selected or moved by keyboard.** The keys belong to the `ServoMap`
   widget, which never gets keyboard focus. Fix problem 1 first, since this
   makes it possible to move the robot again.
3. **The app can hang at startup** if the Maestro doesn't answer, because `config.yml`
   sets no serial timeout.
4. **Travel limits haven't been checked** against the robot's actual legs.

Unfinished features:

5. **Angle mode does nothing**, although it's the default. It always reads 123.4°.
   The two calibration points per servo are still placeholders.
6. **Bottom-joint angles look wrong** (C, F, I and L): maximum 0°, minimum 42.05°, home 100°.
7. **Home Servos and Save Config aren't connected.** An old Save is in
   `spotbot/spotbot.orig.py`; the old Home was never more than a menu entry there.
8. **Load Config, Speed, Acceleration and Sequence** are menu entries with no code.
9. **Poses:** `pose_config.yml` is named in the config, but nothing reads it and it doesn't exist.

## Next steps

1. Decide how a servo starts from off. Proposed: up and down do nothing until a
   confirmed "home" action starts it.
2. Fix keyboard control and the startup hang, in the simulator.
3. With someone at the robot, check the limits and calibrate one servo at a time.
4. Finish angle mode, homing and saving, then start on poses and walking.

## Cleanup candidates

Nothing in the app uses these files, and all are kept in git history:

- Old versions: `spotbot/spotbot.orig.py`, `spotbot/spotbot.css.bak`,
  `spotbot/Widgets/{body,footer,menu}.orig.py`, `spotbot/Widgets/status copy.py`,
  `servo_config.yml.bak`, `servo_config.yml.bak2`
- Experiments: `modal.py`, `modal01.css`, `test.py`, `test.out`, `spotbot/sample.py`,
  `spotbot/dialogtest.py`, `tests/grid.py`, `tests/grid2.py`, `tests/layout.py`, `tests/layout.css`

Port Save Config before removing `spotbot.orig.py`.
