# Calibration Screen Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One screen that moves the robot through four key poses, lets the owner correct any joint, and saves positions, degree scale and limits.

**Architecture:** All decisions live in plain classes with no Textual and no real clock: geometry and routes, saved values, and a `CalibrationSession` advanced by `tick(now)`. The screen shows the session's state and passes on key presses. One worker thread does the ticking, so slow serial reads never freeze the screen, and cutting the relay never waits for that thread.

**Tech Stack:** As the app update plan, which must be finished through Task 6 first.

**Spec:** `docs/superpowers/specs/2027-01-01-calibration-screen-design.md`

## Global Constraints

- Joint angles: knee 0 folded, 90 square, 180 straight; upper leg 0 level, 90 down; shoulder 90 vertical, 120 out, 75 in.
- Nominal scale 7.16 µs per degree. Absolute range 500 to 2000 µs.
- Allowances: 5° past a saved point or limit; 15° past a prediction; 20° if marked repaired. An unmeasured joint stops 10° short of its prediction.
- Start order: shoulders, upper legs, knees. Knees start 3° open, or 20° open if repaired.
- Moves run at 15° per second. Shins stay within 5° of vertical between Shins down and Tall.
- No timeout while holding, except: 10 minutes without a key, then a 30 second warning, then cut.
- Cutting power: relay first, then all channels off.
- No task moves the robot except Task 7, which needs the owner present and a fresh "go" for each stage.

## Review Focus

1. Space is pressed while a serial read is blocked: the relay opens without waiting for it (Task 3).
2. Power is cut in Tall, then switched on again: the session restarts at Resting and asks for the legs to be folded (Task 3).
3. The app is killed with SIGKILL: the watchdog releases the relay within 2 s (Task 4).
4. Snap is pressed while a joint is still moving: it is refused, so a half-way position is never saved (Task 3).
5. Saving fails after a snap: the screen says so, keeps the values as unsaved, and holds the pose (Task 5).

## Files

| File | Job |
|---|---|
| `spotbot/calibration/joints.py` | The 12 joints, direction signs, predictions |
| `spotbot/calibration/poses.py` | Poses, routes, move interpolation |
| `spotbot/calibration/results.py` | Snap, repair shift, degree scale, limits |
| `spotbot/calibration/session.py` | `CalibrationSession` |
| `spotbot/calibration/watchdog.py` | Separate process that releases the relay |
| `spotbot/screens/calibrate.py` | The screen |

---

### Task 1: Joints, poses and routes

**Files:** Create `joints.py`, `poses.py`. Test `tests/calibration/test_poses.py`.

**Interfaces:** Produces
- `JOINTS: dict[str, Joint]` by servo letter; `Joint(letter, channel, leg, kind, sign)`, `kind` in `"knee" | "upper" | "shoulder"`, `sign` is +1 when a longer pulse increases the angle
- `predict(joint, points: PointFile, name: str) -> float`: the saved value, or Resting plus `sign * 7.16 * degrees`
- `POSES: dict[str, Pose]` for `resting`, `shins_down`, `tall`, `wide`, plus the internal `fronts_down`; `Pose(key, title, instruction, points: dict[kind, name])`
- `route(start: str, end: str) -> list[str]`
- `interpolate(a: dict[str, float], b: dict[str, float], fraction: float) -> dict[str, float]`, and `duration(a, b) -> float` seconds for the longest joint at 15° per second

- [ ] **Step 1:** Write failing tests:

```python
SIGNS = {4: 1, 0: -1, 12: 1, 8: -1,  5: -1, 1: 1, 13: -1, 9: 1,  6: -1, 2: 1, 14: 1, 10: -1}

def test_first_predictions():                       # approx abs=0.01
    # A square 540 + 7.16*90 = 1184.4; G square 1916 - 644.4 = 1271.6
    # A straight 1828.8; G straight 627.2; B down 1083.35; H down 1473.15
    # C out (30 deg) 1259 - 214.8 = 1044.2; I out 1552.55
def test_routes_only_use_neighbours():
    assert route("tall", "wide") == ["tall", "shins_down", "resting", "wide"]
    assert route("resting", "tall") == ["resting", "shins_down", "tall"]
def test_shins_stay_vertical_between_shins_down_and_tall():
    # every 1% of the move: abs(upper + 180 - knee - 90) <= 5 for all legs
def test_no_route_has_upper_legs_down_with_knees_square():
    # sample every route each 1%: never upper > 60 and 60 < knee < 120 on the same leg
def test_all_joints_arrive_together(): ...          # fraction 1.0 equals the target exactly
```

- [ ] **Step 2:** Run. Expected: FAIL. **Step 3:** Implement. **Step 4:** Run. Expected: PASS. Commit: `Add calibration poses and safe routes`.

### Task 2: Saving, repair shift and limits

**Files:** Create `results.py`. Test `tests/calibration/test_results.py`.

**Interfaces:** Produces
- `allowed(joint, servo, points, name, repaired: bool) -> tuple[float, float]`
- `snap(reported: dict[str, float], pose: Pose, points, today: str) -> None`; changes only joints whose value differs
- `apply_shift(joint, servo, points, delta_us: float) -> None`; moves the other points and both limits, and marks them `check`
- `apply_scale(joint, servo, points) -> None`; fills `angle1` and `angle2`: knee `square`/`straight`, upper `level`/`down`, shoulder `vertical`/`out`
- `folded_angle(joint, points) -> float | None`
- `suggest_limits(joint, servo, points) -> tuple[int, int]`
- `refit_advice(joint, us: float) -> str | None`; text when outside 500-2000

- [ ] **Step 1:** Write failing tests:

```python
def test_snap_changes_a_shared_point_once(): ...      # B level snapped in shins_down is used by resting and wide
def test_allowances():
    # A folded saved 540: lower bound 540 - 35.8 = 504.2; repaired: 500 (absolute), not 396.8
    # A square, unmeasured: 1184.4 +/- 107.4
def test_repair_shift_moves_other_points_and_limits(): ...   # +100 µs; all others check=True; snapped one not
def test_folded_angle_warns_only_beyond_10_degrees(): ...
def test_limits_round_towards_the_safe_side():
    # knee folded..170, upper 0..135, shoulder 75..120; min rounds up, max rounds down; mirrored joints swap ends
def test_refit_advice_names_the_direction(): ...      # A at 440 and G at 2028 advise; A at 540 is None
def test_limits_are_not_suggested_without_both_points(): ...  # ValueError
```

- [ ] **Step 2:** Run. Expected: FAIL. **Step 3:** Implement. **Step 4:** Run. Expected: PASS. Commit: `Work out calibration results, repair shifts and limits`.

### Task 3: The session

**Files:** Create `session.py`. Test `tests/calibration/test_session.py`, with a fake clock and the simulated Maestro.

**Interfaces:** Produces `CalibrationSession(bank, points, today)` with
- state: `phase` (`"off" | "starting" | "moving" | "holding" | "cut"`), `pose: str`, `reported: dict[str, float]`, `changed: dict[str, float]`, `at_stop: set[str]`, `repaired: set[str]`, `cut_reason: str | None`, `idle_warning: int | None`
- commands: `mark_repaired(letter)`, `power_on()`, `go(pose)`, `adjust(letter, us)`, `snap()`, `discard()`, `check_limit(letter, end, from_pose)`, `halt()`, `finish()`, `key_pressed(now)`, `cut(reason)`
- `tick(now: float)`: sends the next positions, reads one channel, and applies the safety rules

- [ ] **Step 1:** Write failing tests:

```python
def test_start_order_and_knee_offsets(): ...        # C I F L, B H E K, A G D J; A first at 561.48, then closes to 540
def test_repaired_knee_starts_20_degrees_open(): ...      # A first at 683.2
def test_unmeasured_pose_stops_10_degrees_short(): ...    # A for shins_down: 1184.4 - 71.6 = 1112.8
def test_adjust_goes_past_a_limit_only_by_the_allowance(): ...   # and every other joint keeps its normal limits
def test_snap_saves_what_the_maestro_reports(): ...       # stored_min 544: adjust D to 535, snap saves 544, D in at_stop
def test_snap_is_refused_while_moving(): ...
def test_space_cuts_without_waiting_for_serial(): ...     # a read blocked on an Event; cut() from another thread; relay off in < 0.1 s
def test_cut_during_a_move_sends_no_more_positions(): ...
def test_after_a_cut_the_session_restarts_from_resting(): ...    # also when cut in tall
def test_cuts_on_trouble(fault): ...   # unexpected channel 16 active; own channel drops to 0; silent Maestro
def test_idle_warning_then_cut(): ...  # 600 s -> warning 30; 630 s -> cut; a key at 620 s clears it
def test_holding_with_keys_never_cuts(): ...              # a key every 5 minutes for 2 hours
def test_rear_upper_limit_check_moves_the_fronts_down_first(): ...
def test_knee_limit_check_only_moves_180_to_170(): ...
def test_halt_stops_a_limit_check_where_it_is(): ...
def test_shoulder_inward_limit_keeps_the_tighter_result(): ...   # checked from resting and tall
def test_finish_returns_by_the_route_then_cuts(): ...
```

- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. Widen the driver's range for a joint only while this session is powered, and restore the saved limits in `cut`. `cut` calls `relay.off()` before taking any lock. Read one channel per tick, so all 18 are checked about once a second. All waiting is by comparing `now`; no `sleep`.
- [ ] **Step 4:** Run. Expected: PASS. Commit: `Add the calibration session with its safety rules`.

### Task 4: Watchdog and lost connections

**Files:** Create `watchdog.py`. Modify `spotbot/spotbot.py`. Test `tests/calibration/test_watchdog.py`.

**Interfaces:** Produces `start_watchdog(pid: int, release: list[str]) -> subprocess.Popen`. The app passes `["raspi-gpio", "set", "27", "ip", "pd"]`, with the pin from `config.yml`, and only when not in test mode.

- [ ] **Step 1:** Write failing tests using real processes and a `release` command that creates a file: SIGKILL the parent and the file appears within 2 s; a normal exit does the same; while the parent lives it does not appear. Also: SIGHUP and SIGTERM to the app cut power through the session.
- [ ] **Step 2:** Run. Expected: FAIL. **Step 3:** Implement as a detached process that checks the parent every 0.5 s and ignores SIGHUP. An active-low relay needs its own release command: if `active_high` is false, use `pu`. **Step 4:** Run. Expected: PASS. Commit: `Release the relay if the app dies`.

### Task 5: The screen

**Files:** Create `spotbot/screens/calibrate.py`. Modify `spotbot/spotbot.py`, `spotbot/screens/main.py`, `spotbot/spotbot.css`. Test `tests/calibration/test_screen.py`.

**Interfaces:** Consumes `CalibrationSession`. Produces `CalibrateScreen`, opened by menu entry `C` or `--calibrate`.

- [ ] **Step 1:** Write failing tests with real key presses at 80x24:

```python
async def test_full_session_by_keyboard(): ...         # all four poses adjusted and snapped; both files hold the values
async def test_screen_matches_the_design(): ...        # title, instruction, 12 values, "(stop)", "[1243.25 > 1258.25]", key help
async def test_plus_always_increases_the_angle(): ...  # A rises, G falls
async def test_steps_cycle_1_5_20(): ...
async def test_space_cuts_from_every_phase_and_dialog(): ...   # also with a pop-up open
async def test_leaving_with_changes_asks(): ...        # snap, discard, or stay
async def test_repair_offer_after_first_snap(): ...    # accept and decline
async def test_failed_save_keeps_changes_and_says_so(): ...
async def test_other_poses_affected_are_shown(): ...
async def test_limits_list_shows_unchecked(): ...
async def test_keys_respond_while_serial_is_slow(): ...  # 30 ms per read, highlight moves in < 0.3 s
```

- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement with the keys in the design. Tick at 20 Hz in a Textual thread worker; refresh the display from a 10 Hz timer. Main-screen servo control is closed while this screen is powered, and leaving it cuts power.
- [ ] **Step 4:** Run the full suite on 3.10 and 3.13. Expected: PASS. Run `uv run spotbot -t --calibrate` in a real terminal and look at it. Commit: `Add the calibration screen`.

### Task 6: Keep the old tools from blocking a calibration

**Files:** Modify `tests/test_joint_test.py`, `README.md`, `docs/STATUS.md`, `docs/CALIBRATION-NOTES.md`.

- [ ] **Step 1:** Change `test_limits_match_the_servo_config` to compare with a copy of today's limits in `tests/data/servo_config_2026-12-31.yml`. Point value tests that read the live config or `pose_config.yml` at copies too, so a new calibration can't fail the suite.
- [ ] **Step 2:** Prove it: change a limit and a point in temporary copies of the live files, run the suite against them, and restore. Expected: PASS.
- [ ] **Step 3:** Document how to calibrate, and how to copy `pose_config.yml` and `servo_config.yml` from the Pi to the Mac and commit them. Commit: `Document calibration and free the tests from live values`.

### Task 7: First calibration on the robot

The owner is beside the robot, the body is propped up, and the plug is in reach. Each stage needs its own "go".

- [ ] **Step 1:** Install on the Pi. Check the relay is low. Run `uv run spotbot --calibrate` without powering on.
- [ ] **Step 2:** Power on, hold Resting, press Space. Expected: power cuts at once.
- [ ] **Step 3:** Adjust one joint by 5 µs, snap, and check the saved file.
- [ ] **Step 4:** Shins down, then Tall, then Wide, stopping after each for the owner's OK.
- [ ] **Step 5:** Limits, one joint at a time.
- [ ] **Step 6:** Copy the results to the Mac, review the differences with the owner, and commit. Ask whether to remove `tools/jog.py` and `tools/joint_test.py`.
