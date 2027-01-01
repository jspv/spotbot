# App Update Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move spotbot to uv and current packages, with a rebuilt interface that can select and move servos safely by keyboard.

**Architecture:** The driver, config and simulator code stay. Everything that touches Textual is rebuilt on its own `Screen`, `ModalScreen`, `OptionList` and `Footer`, replacing the custom focus and binding code. Hardware rules (starting from off, relay order) live in one plain class, `ServoBank`, which the calibration screen also uses.

**Tech Stack:** Python 3.10 and 3.13, uv, Textual 8.2.8, rich, pyserial, ruamel.yaml, schema, pytest, pytest-asyncio.

**Spec:** `docs/superpowers/specs/2027-01-01-calibration-screen-design.md`, "Step 1" and "Also needed"

## Global Constraints

- `requires-python = ">=3.10"`; the suite passes on 3.10 and 3.13.
- `RPi.GPIO` installs only on 32-bit ARM Linux, and is imported only when not in test mode.
- No task moves the robot. Automated tests use the simulator only.
- The main screen never moves a servo that is off. It can only be started at its saved Resting position, after a confirmation.
- Serial timeout is 0.5 s.
- Keep existing keys: `a`-`l` select, `m` multi-select, up/down adjust, `0` off, `=` home, `.` menu, `\` servo power, `q` quit.
- Work on branch `feature/app-update`, from `feature/sim-and-servo-limits`. Pushing needs the owner's OK.

## Review Focus

1. Servo power is switched on while the Maestro still holds old targets: every channel is set to off first (Task 4).
2. The Maestro doesn't answer at startup: the app exits with a plain message, relay off (Task 5).
3. Up is pressed with an "off" servo in a multi-selection: the others move, it stays off, and a message says why (Task 5).
4. Saving is interrupted or the disk is full: the old config is intact (Task 2).
5. The terminal is 80x24, as over SSH: all 12 servos and the power state are visible (Task 5).

## Files

| File | Job |
|---|---|
| `pyproject.toml`, `uv.lock` | Packaging |
| `spotbot/files.py` | `save_yaml`: atomic save with a backup |
| `spotbot/points.py`, `pose_config.yml` | Saved measured points per joint |
| `spotbot/bank.py` | `ServoBank`: relay and servo rules |
| `spotbot/Servos.py` | Adds degree conversion |
| `spotbot/spotbot.py` | Arguments, hardware setup, `Spotbot` app |
| `spotbot/screens/main.py`, `menu.py`, `confirm.py` | Main screen, menu pop-up, yes/no pop-up |
| `spotbot/Widgets/servo_table.py` | The two six-servo tables |
| Deleted | `poetry.lock`, `runspot.py`, `spotbot/add_menus.py`, `spotbot/utils.py`, `spotbot/spotbot.orig.py`, `spotbot/Widgets/{body,config,dialog,menu,status}.py` |

---

### Task 1: uv and current packages

**Files:** Modify `pyproject.toml`, `.vscode/launch.json` (only if it names poetry), `README.md`. Create `uv.lock`. Delete `poetry.lock`, `runspot.py`.

**Interfaces:** Produces the commands `uv run spotbot` and `uv run pytest`.

- [ ] **Step 1:** Replace `pyproject.toml` with a standard `[project]` table: name `spotbot`, version `0.1.0`, `requires-python = ">=3.10"`, script `spotbot = "spotbot.spotbot:main"`, build backend `hatchling`. Dependencies: `textual>=8.2.8`, `rich>=15`, `pyserial>=3.5`, `ruamel.yaml>=0.19.1`, `schema>=0.7.8`, and `RPi.GPIO>=0.7.1; sys_platform == 'linux' and (platform_machine == 'armv7l' or platform_machine == 'armv6l')`. Dev group: `pytest>=9.2`, `pytest-asyncio>=1.5`, `textual-dev`, `ruff`. Set `asyncio_mode = "auto"` and `testpaths = ["tests"]`. Leave out `unbored`. Keep the author name; leave out the email address.
- [ ] **Step 2:** Run `uv lock && uv sync`. Expected: both succeed.
- [ ] **Step 3:** Run `uv run pytest -q tests/test_servo_limits.py tests/test_servo_config.py tests/test_joint_test.py tests/test_jog.py tests/test_spotbot.py`. Expected: all pass except tests that import `spotbot.spotbot`. Record which fail; Task 5 fixes them.
- [ ] **Step 4:** Repeat Step 3 with `UV_PROJECT_ENVIRONMENT=.venv313 uv run --python 3.13 pytest ...`, and add `.venv313/` to `.gitignore`. Expected: same result.
- [ ] **Step 5:** Replace the setup instructions in `README.md` with `uv sync` and `uv run spotbot -t`. Commit: `Move from poetry to uv and update packages`.

### Task 2: Save safely, and convert degrees

**Files:** Create `spotbot/files.py`. Modify `spotbot/Servos.py`, `spotbot/file_utils.py`, `config.yml`. Test `tests/test_files.py`, `tests/test_angles.py`.

**Interfaces:** Produces
- `save_yaml(path: str | Path, data) -> None`
- `Servo.us_to_deg(us: float) -> float | None` and `Servo.deg_to_us(deg: float) -> float | None`; `None` when `angle1_us == angle2_us`
- `Servo.position_angle -> float | None`; its setter raises `ValueError` when uncalibrated

- [ ] **Step 1:** Write the failing tests:

```python
def test_save_keeps_the_previous_version(tmp_path):
    path = tmp_path / "x.yml"; path.write_text("a: 1\n")
    save_yaml(path, {"a": 2})
    assert path.read_text() == "a: 2\n"
    assert (tmp_path / "x.yml.bak").read_text() == "a: 1\n"

def test_failed_save_leaves_the_file_alone(tmp_path, monkeypatch):
    path = tmp_path / "x.yml"; path.write_text("a: 1\n")
    monkeypatch.setattr(os, "replace", raise_oserror)
    with pytest.raises(OSError): save_yaml(path, {"a": 2})
    assert path.read_text() == "a: 1\n"
    assert not list(tmp_path.glob("*.tmp"))

@pytest.mark.parametrize("p1, p2, us, deg", [
    ((1184.25, 90.0), (1828.75, 180.0), 1506.5, 135.0),    # left knee: rises
    ((1271.5, 90.0), (627.0, 180.0), 949.25, 135.0)])      # right knee: falls
def test_degrees_both_ways(p1, p2, us, deg): ...           # us_to_deg and deg_to_us, approx abs=0.01

def test_placeholder_points_give_no_angle(): ...           # 300/300: both return None, setter raises ValueError
def test_saving_servo_config_keeps_quarter_us(tmp_path): ...  # angle1_us = 1184.25 survives save and reload
```

- [ ] **Step 2:** Run them. Expected: FAIL, names not defined.
- [ ] **Step 3:** Implement. `save_yaml` writes a `.tmp` beside the file, calls `fsync`, copies the current file to `.bak`, then `os.replace`. `ServoConfiFile.save` uses it. The schema takes `Or(int, float)` for `angle1_us` and `angle2_us`. Remove the `print` in `Servo.__init__`, and the unused `scale` and `zeropoint`. Set `timeout: 0.5` in `config.yml`.
- [ ] **Step 4:** Run `uv run pytest -q tests/test_files.py tests/test_angles.py tests/test_servo_limits.py`. Expected: PASS. Commit: `Save configs safely and convert between degrees and pulses`.

### Task 3: Saved points

**Files:** Create `spotbot/points.py`, `pose_config.yml`. Test `tests/test_points.py`.

**Interfaces:** Produces
- `Point(us: float | None, measured: str | None, check: bool)` dataclass
- `PointFile(path)` with `.get(letter: str, name: str) -> Point`, `.set(letter, name, us, measured, check=False)`, `.save()`
- Point names: knee `folded`, `square`, `straight`; upper leg `level`, `down`; shoulder `vertical`, `out`
- `resting_us(points: PointFile, servo: Servo) -> float | None`, from `folded`, `level` or `vertical`

- [ ] **Step 1:** Write failing tests: the shipped file holds these Resting values, all `measured: 2026-12-31`, and every other point has `us: null`. `set`, `save` and reload gives the same value. A missing file, unknown letter or a pulse outside 300-3000 gives `SystemExit` naming the file.

```python
RESTING = {4: 540, 5: 1727.75, 6: 1259, 0: 1916, 1: 828.75, 2: 1337.75,
           12: 544, 13: 1736.75, 14: 1243.25, 8: 1928, 9: 855.75, 10: 1215.25}
```

- [ ] **Step 2:** Run. Expected: FAIL. **Step 3:** Implement with `schema` and `save_yaml`, keyed by servo letter. **Step 4:** Run. Expected: PASS. Commit: `Keep measured joint positions in pose_config.yml`.

### Task 4: One place for the servo rules

**Files:** Create `spotbot/bank.py`. Modify `spotbot/simulation.py`, `spotbot/GPIO.py`. Test `tests/test_bank.py`.

**Interfaces:** Produces
- `SPEED = 4` (100 µs per second)
- `ServoBank(servos: dict[str, Servo], ctl, relay, points: PointFile)` with
  `power_on()`, `power_off()`, `powered: bool`, `start(letter: str)`, `stop(letter: str)`, `nudge(letter: str, us: float) -> bool`
- `NotReady(Exception)`
- `SimulatedRelay` and `Relay` both have `on()`, `off()`, `is_active()`, `close()`. `SimulatedRelay.log: list[bool]`
- `SimulatedMaestroPort.stored_min: dict[int, int]` (channel to quarter-µs) and `.silent: bool`

- [ ] **Step 1:** Write failing tests. Use one list recording relay changes and Maestro commands in order.

```python
def test_power_on_switches_every_servo_off_first(): ...   # 12 zero targets come before relay on
def test_power_off_opens_the_relay_before_anything_else(): ...
def test_power_off_works_when_the_maestro_is_silent(): ...  # relay off, no exception
def test_start_uses_resting_at_slow_speed(): ...          # A: speed 4, then target 540
def test_start_needs_power_and_a_saved_position(): ...    # NotReady, nothing sent
def test_nudge_ignores_a_servo_that_is_off(): ...         # returns False, nothing sent
def test_nudge_stops_at_the_limit(): ...                  # A at 1930 +100 -> 1936
def test_simulated_maestro_keeps_its_own_minimum(): ...   # stored_min {12: 2176}: sent 535, reports 544
```

- [ ] **Step 2:** Run. Expected: FAIL. **Step 3:** Implement. `Relay.close()` must be safe to call twice. **Step 4:** Run. Expected: PASS. Commit: `Put the servo power and start rules in one class`.

### Task 5: The rebuilt interface

**Files:** Create the three `screens/` files, `spotbot/Widgets/servo_table.py` and `tests/test_main_screen.py`. Rewrite `spotbot/spotbot.py`, `spotbot/spotbot.css`, `tests/test_simulation.py`. Delete the old widgets, `add_menus.py`, `utils.py`.

**Interfaces:**
- Consumes: `ServoBank`, `NotReady`, `PointFile`, degree conversion.
- Produces: `Spotbot(argv: list[str] | None = None)` with `.bank`, `.servos`, `.points`, `.servo_configfile`; `MainScreen.selection: list[str]`; `ConfirmScreen(question: str)`, a `ModalScreen[bool]`; `MenuScreen(title: str, items: list[MenuItem])`, a `ModalScreen[str | None]`; `MenuItem(key: str, label: str, result: str | None)`, where `None` shows it as unavailable.

- [ ] **Step 1:** Write failing tests with `app.run_test(size=(80, 24))` and real key presses:

```python
async def test_select_start_and_adjust_by_keyboard(): ...
    # \ y, a, = y -> A reports 540; m not needed; "." "i" "x" sets 10 µs; up -> 550
async def test_up_does_not_move_a_servo_that_is_off(): ...   # mixed selection: B moves, A stays 0, notification shown
async def test_declining_power_leaves_it_off(): ...          # \ n
async def test_zero_switches_the_selected_servo_off(): ...
async def test_quit_cuts_power(): ...                        # powered, q y -> relay off, all targets 0
async def test_crash_cuts_power(): ...                       # exception in a handler -> relay off
async def test_unavailable_menu_items_do_nothing(): ...      # L, D, A, E
async def test_save_config_writes_the_file(): ...
async def test_all_servos_and_power_state_fit_80x24(): ...   # 12 rows and "Servo Relay" within the visible region
def test_silent_maestro_exits_with_a_message(): ...          # SystemExit containing "Maestro did not answer"; relay off
```

Port every test in `tests/test_simulation.py` to the new names, keeping its meaning.

- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. Keep the menu wording and letters in `add_menus.py`; the first entry becomes `("C", "Calibrate")`, unavailable until the next plan. Default µs step is 10, not 100, which is a 14° jump. In degree mode, an uncalibrated servo shows `-` and doesn't move, with a message. `=` starts the selected servos, or all if none, one at a time 0.5 s apart without blocking the screen. Cut power in `App.run`'s `finally` and with `atexit`.
- [ ] **Step 4:** Run `uv run pytest -q`, and again on 3.13. Expected: all pass, no warnings from spotbot.
- [ ] **Step 5:** Start `uv run spotbot -t` in a real 80x24 terminal. Select, start, adjust and quit. Look at a screenshot from `app.save_screenshot()`. Commit: `Rebuild the interface on current Textual`.

### Task 6: Clean up and document

**Files:** Delete `spotbot/spotbot.orig.py`. Modify `README.md`, `docs/STATUS.md`.

- [ ] **Step 1:** Confirm nothing imports the deleted files: `grep -rnE 'spotbot\.orig|add_menus|unbored|poetry' --include='*.py' --include='*.toml' --include='*.md' . --exclude-dir=.venv --exclude-dir=.venv313 --exclude-dir=superpowers`. Expected: only historical notes.
- [ ] **Step 2:** In `docs/STATUS.md`, move the fixed problems (start from off, keyboard, startup hang, Save) out of "Known problems" and update "Next steps".
- [ ] **Step 3:** Run the full suite on both Pythons. Commit: `Remove the old interface and update the notes`.

### Task 7: Install on the Pi

Needs the owner's go-ahead on the day, because it replaces the app on the Pi. Servo power stays off throughout.

- [ ] **Step 1:** Check that GPIO 27 is low and nothing uses `/dev/ttyS0`.
- [ ] **Step 2:** On the Pi, run `tar -czf ~/spotbot-old-$(date +%F).tar.gz -C ~/src spotbot`. Compare the archive with the folder using `tar -dzf`. Expected: no differences. Copy it to `/Users/jspv/src/patch-admin/` and compare checksums.
- [ ] **Step 3:** Put the new version in `~/src/spotbot`, moving the old folder aside until Step 5 passes. Install uv for the `pi` user only, then `uv sync --no-dev`, using the existing Python 3.10.
- [ ] **Step 4:** Run `uv run spotbot -t`. Record startup time, memory (`ps -o rss`) and whether keys feel immediate. Tell the owner if startup is over 20 s or memory is over 150 MB.
- [ ] **Step 5:** Run it once without `-t`, with servo power off. Expected: every servo reads off, and quitting leaves GPIO 27 low. Then remove the moved-aside folder.
- [ ] **Step 6:** Update `/Users/jspv/src/patch-admin/PI.md` and `docs/STATUS.md`. Commit.
