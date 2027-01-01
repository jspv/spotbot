"""The calibration screen, driven by real key presses at 80x24, with time running 50 times faster."""
import threading
import time

import pytest

from textual.widgets import Static

from spotbot.points import PointFile
from spotbot.screens import calibrate
from spotbot.screens.confirm import ConfirmScreen
from spotbot.screens.main import MainScreen
from spotbot.screens.menu import MenuScreen

SIZE = (80, 24)


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(calibrate, "clock", lambda: time.monotonic() * 50)
    monkeypatch.setattr(calibrate, "TICK", 0.01)
    monkeypatch.setattr(calibrate, "today", lambda: "2027-01-02")


class Clock:
    """Time at an adjustable speed, for watching something that is over quickly."""

    def __init__(self):
        self.speed, self.now, self.seen = 50, 0.0, time.monotonic()

    def __call__(self):
        seen = time.monotonic()
        self.now += max(0.0, seen - self.seen) * self.speed
        self.seen = seen
        return self.now


@pytest.fixture
def opened(app):
    """The app, already on the calibration screen."""
    app.open_calibration = True
    return app


async def press(pilot, *keys):
    for key in keys:
        await pilot.press(key)
        await pilot.pause()


async def wait_for(pilot, condition, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            await pilot.pause(0.12)  # let the display catch up
            return
        await pilot.pause(0.02)
    raise AssertionError(f"waited {seconds} s; {screen(pilot.app).session.phase}, "
                         f"{screen(pilot.app).session.cut_reason}")


def screen(app):
    return next(s for s in app.screen_stack if isinstance(s, calibrate.CalibrateScreen))


def text(app, selector):
    return str(screen(app).query_one(selector).render())


def cell(app, letter):
    return text(app, f"#joint-{letter}")


def messages(app):
    return " ".join(n.message for n in app._notifications)


async def holding(pilot, pose):
    session = screen(pilot.app).session
    await wait_for(pilot, lambda: session.phase == "holding" and session.pose == pose)


async def power_on(pilot):
    await press(pilot, "enter", "y")
    await holding(pilot, "resting")


async def set_new_joints(pilot):
    """Bring each unmeasured joint 10 degrees up to its prediction."""
    app = pilot.app
    for row, letters in enumerate(calibrate.GRID):
        for column, letter in enumerate(letters):
            if letter in screen(app).session.unset:
                screen(app).cursor = (row, column)
                for _ in range(4):
                    await press(pilot, "plus")


def us(app, letter):
    """Where the simulated Maestro has the servo, without using the serial port."""
    return app.servo_ctl._port.positions[app.servos[letter].channel] / 4


async def test_opens_from_the_menu_with_power_off(app):
    async with app.run_test(size=SIZE) as pilot:
        await press(pilot, "backslash", "y")
        await press(pilot, "full_stop", "c")
        assert isinstance(app.screen, calibrate.CalibrateScreen)
        assert not app.bank.powered
        await press(pilot, "q")
        assert isinstance(app.screen, MainScreen)


async def test_screen_matches_the_design(opened):
    async with opened.run_test(size=SIZE) as pilot:
        await power_on(pilot)
        assert "Pose 1 of 4: RESTING" in text(opened, "#title") and "SERVOS ON" in text(opened, "#title")
        assert "Upper legs level" in text(opened, "#instruction")
        await wait_for(pilot, lambda: [cell(opened, k).strip() for k in "ABC"]
                       == ["540", "1727.75", "1259"])
        for words in ("SPACE: CUT POWER", "Enter: snap + next pose", "r: mark repaired"):
            assert words in text(opened, "#help")
        for widget in screen(opened).query("Static"):
            assert opened.screen.region.contains_region(widget.region), widget


async def test_changed_and_stopped_joints_are_marked(opened):
    opened.servo_ctl._port.stored_min[12] = 544 * 4
    async with opened.run_test(size=SIZE) as pilot:
        await power_on(pilot)
        await press(pilot, "down", "down", "minus")  # rear left knee
        await wait_for(pilot, lambda: "(stop)" in cell(opened, "D"))
        await press(pilot, "right", "right", "plus", "plus", "plus")
        await wait_for(pilot, lambda: "[1243.25 > 1258.25]" in cell(opened, "F"))


async def test_plus_always_increases_the_angle(opened):
    async with opened.run_test(size=SIZE) as pilot:
        await power_on(pilot)
        await press(pilot, "plus", "down", "plus")  # both front knees open
        await wait_for(pilot, lambda: us(opened, "A") == 545 and us(opened, "G") == 1911)


async def test_steps_cycle_5_20_1(opened):
    async with opened.run_test(size=SIZE) as pilot:
        await power_on(pilot)
        for expected in (560, 561, 566):
            await press(pilot, "s", "plus")
            await wait_for(pilot, lambda e=expected: us(opened, "A") == e)


async def test_full_session_by_keyboard(opened, configs):
    async with opened.run_test(size=SIZE, notifications=True) as pilot:
        await power_on(pilot)
        await press(pilot, "s")  # 20 us steps
        await press(pilot, "enter")
        for pose in ("shins_down", "tall", "wide"):
            await holding(pilot, pose)
            await set_new_joints(pilot)
            await press(pilot, "enter")
        await holding(pilot, "resting")
        assert "All poses are done" in messages(opened)
        await press(pilot, "q")
        end = time.monotonic() + 8
        while not isinstance(opened.screen, MainScreen) and time.monotonic() < end:
            await pilot.pause(0.05)
        assert isinstance(opened.screen, MainScreen) and not opened.bank.powered
    points = PointFile(configs / "pose_config.yml")
    for letter, names in {"A": ("square", "straight"), "H": ("down",), "I": ("out",)}.items():
        for name in names:
            assert points.get(letter, name).measured == "2027-01-02"
    assert "angle1_us: 300" not in (configs / "servo_config.yml").read_text()


@pytest.mark.parametrize("keys", [[], ["p"], ["l"], ["minus", "q"]],
                         ids=["holding", "pose menu", "limits menu", "unsaved question"])
async def test_space_cuts_even_with_a_popup_open(opened, keys):
    async with opened.run_test(size=SIZE) as pilot:
        await power_on(pilot)
        await press(pilot, *keys)
        await press(pilot, "space")
        assert not opened.relay.is_active()
        await wait_for(pilot, lambda: us(opened, "A") == 0)
        assert "Space" in text(opened, "#message")


async def test_a_change_lost_to_a_cut_is_not_shown(opened):
    async with opened.run_test(size=SIZE) as pilot:
        await power_on(pilot)
        await press(pilot, "right", "minus", "space")
        await pilot.pause(0.2)
        assert cell(opened, "B").strip() == "1727.75"


async def test_space_cuts_while_starting_and_moving(opened):
    async with opened.run_test(size=SIZE) as pilot:
        await press(pilot, "enter", "y")
        session = screen(opened).session
        await wait_for(pilot, lambda: opened.relay.is_active())
        await press(pilot, "space")
        assert not opened.relay.is_active()
        await wait_for(pilot, lambda: session.stopped)
        await power_on(pilot)
        await press(pilot, "enter", "space")
        assert not opened.relay.is_active() and session.phase == "cut"


async def test_space_cuts_on_the_main_screen_too(app):
    async with app.run_test(size=SIZE) as pilot:
        await press(pilot, "backslash", "y", "q", "space")
        assert not app.relay.is_active()


@pytest.mark.parametrize("choice, saved, left", [("s", 1732.75, True), ("d", 1727.75, True),
                                                 ("q", 1727.75, False)])
async def test_leaving_with_changes_asks(opened, configs, choice, saved, left):
    async with opened.run_test(size=SIZE) as pilot:
        await power_on(pilot)
        await press(pilot, "right", "minus")  # the upper leg's angle falls as the pulse rises
        await press(pilot, "p")
        assert isinstance(opened.screen, MenuScreen)
        await press(pilot, choice)
        if left:
            await wait_for(pilot, lambda: isinstance(opened.screen, MenuScreen))
            await press(pilot, "4")
            await holding(pilot, "wide")
        else:
            await pilot.pause(0.2)
            assert screen(opened).session.changed == {"B": 1732.75}
    assert PointFile(configs / "pose_config.yml").get("B", "level").us == saved


@pytest.mark.parametrize("answer, shifted", [("y", True), ("n", False)])
async def test_repair_offer_after_first_snap(opened, configs, answer, shifted):
    opened.points.set("B", "down", 1083.25, "2027-01-01")
    async with opened.run_test(size=SIZE) as pilot:
        await press(pilot, "right", "r")
        await power_on(pilot)
        await press(pilot, "s", *["plus"] * 5)
        await press(pilot, "enter")
        await wait_for(pilot, lambda: isinstance(opened.screen, ConfirmScreen))
        assert "-100" in opened.screen.question
        await press(pilot, answer)
        await holding(pilot, "shins_down")
    down = PointFile(configs / "pose_config.yml").get("B", "down")
    assert down.us == (983.25 if shifted else 1083.25)


async def test_repaired_knee_is_explained_before_power_on(opened):
    async with opened.run_test(size=SIZE) as pilot:
        await press(pilot, "r", "enter")
        assert "A" in opened.screen.question and "20°" in opened.screen.question


async def test_failed_save_keeps_changes_and_says_so(opened, monkeypatch):
    def fail():
        raise OSError("disk full")

    async with opened.run_test(size=SIZE, notifications=True) as pilot:
        await power_on(pilot)
        await press(pilot, "right", "minus")
        monkeypatch.setattr(opened.servo_configfile, "save", fail)
        await press(pilot, "enter")
        await wait_for(pilot, lambda: "disk full" in messages(opened))
        session = screen(opened).session
        assert session.phase == "holding" and session.pose == "resting" and session.changed


async def test_other_poses_affected_are_shown(opened):
    async with opened.run_test(size=SIZE) as pilot:
        await press(pilot, "right")
        await wait_for(pilot, lambda: "SHINS DOWN, WIDE" in text(opened, "#message"))


async def test_limits_list_and_check(opened, configs):
    opened.points.set("B", "down", 1083.25, "2027-01-02")
    async with opened.run_test(size=SIZE, notifications=True) as pilot:
        await power_on(pilot)
        await press(pilot, "l")
        labels = [item.label for item in opened.screen.items]
        assert "Front left upper leg, forwards: not checked" in labels
        assert "Front right upper leg, forwards: measure its poses first" in labels
        await press(pilot, "1")
        session = screen(opened).session
        await wait_for(pilot, lambda: session.phase == "checking")
        assert "Check 1 of 2, shin folded" in text(opened, "#instruction")
        await wait_for(pilot, lambda: session.reported["B"] < 1600)
        await press(pilot, "down")  # any key stops it
        assert session.phase == "holding" and screen(opened).cursor == (0, 1)
        await press(pilot, "enter")
        await wait_for(pilot, lambda: session.limit.number == 2 and session.phase == "checking")
        assert "Check 2 of 2, knee 45° open" in text(opened, "#instruction")
        await press(pilot, "down", "enter")
        await wait_for(pilot, lambda: isinstance(opened.screen, ConfirmScreen))
        assert "TALL" in opened.screen.question  # stopped far too soon
        await press(pilot, "n", "escape")
        await wait_for(pilot, lambda: session.limit is None and session.phase == "holding")
        await press(pilot, "l")
        labels = [item.label for item in opened.screen.items]
        assert "Front left upper leg, forwards: checked with shin folded only" in labels
        await press(pilot, "1")
        await wait_for(pilot, lambda: session.phase == "checking" and session.limit.number == 2)
        await wait_for(pilot, lambda: session.phase == "holding")
        await press(pilot, "enter")
        await wait_for(pilot, lambda: session.limit is None)
    saved = PointFile(configs / "pose_config.yml")
    assert saved.limit_checked("B", "high") and saved.get("B", "forward_folded").us


async def test_limit_check_has_its_own_instructions(opened, configs, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(calibrate, "clock", clock)
    opened.points.set("C", "out", 1044.25, "2027-01-02")
    async with opened.run_test(size=SIZE, notifications=True) as pilot:
        await power_on(pilot)
        await press(pilot, "l")
        number = next(i for i, item in enumerate(opened.screen.items, 1) if "left shoulder" in item.label
                      and "Front" in item.label)
        clock.speed = 2
        await press(pilot, str(number))
        session = screen(opened).session
        await wait_for(pilot, lambda: session.phase == "checking")
        assert "Limit check: Front left shoulder" in text(opened, "#title")
        assert "Pose" not in text(opened, "#title")
        assert "Check 1 of 2, leg folded" in text(opened, "#instruction")
        assert "before it touches" in text(opened, "#message")
        await wait_for(pilot, lambda: session.phase == "holding")
        assert "as far as this check goes" in text(opened, "#message")
        await press(pilot, "enter")
        clock.speed = 50
        await wait_for(pilot, lambda: session.limit.number == 2)
        assert "Check 2 of 2, leg extended" in text(opened, "#instruction")
        await wait_for(pilot, lambda: session.phase == "holding")
        assert "plumb" not in text(opened, "#instruction")
        assert "Don't straighten" in text(opened, "#instruction")
        assert screen(opened).query_one("#help").region.bottom <= SIZE[1]
        await press(pilot, "enter")
        await wait_for(pilot, lambda: session.limit is None and session.phase == "holding")
        assert "plumb" in text(opened, "#instruction")  # an ordinary pose again
    assert PointFile(configs / "pose_config.yml").limit_checked("C", "low")


async def test_cut_during_a_limit_check_ends_its_instructions(opened):
    opened.points.set("B", "down", 1083.25, "2027-01-02")
    async with opened.run_test(size=SIZE) as pilot:
        await power_on(pilot)
        await press(pilot, "l", "1")
        session = screen(opened).session
        await wait_for(pilot, lambda: session.phase == "checking")
        await press(pilot, "space")
        await wait_for(pilot, lambda: session.stopped)
        assert "POWER CUT" in text(opened, "#title") and "Limit check" not in text(opened, "#title")
        assert "How far" not in text(opened, "#instruction")


async def test_keys_respond_while_serial_is_slow(opened):
    read = opened.servo_ctl._port.read

    def slow(size=1):
        time.sleep(0.03)
        return read(size)

    async with opened.run_test(size=SIZE) as pilot:
        opened.servo_ctl._port.read = slow
        await power_on(pilot)
        began = time.monotonic()
        await press(pilot, "right", "down")
        assert time.monotonic() - began < 0.6 and screen(opened).cursor == (1, 1)


async def test_a_bug_in_the_worker_cuts_power(opened, monkeypatch):
    async with opened.run_test(size=SIZE) as pilot:
        await power_on(pilot)
        session = screen(opened).session
        monkeypatch.setattr(session, "_advance", lambda now: 1 / 0)
        await wait_for(pilot, lambda: session.phase == "cut")
        assert not opened.relay.is_active() and "division" in session.cut_reason


async def test_closing_the_app_stops_everything(opened):
    async with opened.run_test(size=SIZE) as pilot:
        await power_on(pilot)
        session = screen(opened).session
        opened.exit()
    opened.shut_down()
    assert not opened.relay.is_active() and session.phase == "cut" and us(opened, "A") == 0


async def test_only_the_worker_uses_the_serial_port(opened):
    """Two threads asking at once would get each other's answers."""
    async with opened.run_test(size=SIZE) as pilot:
        port, users = opened.servo_ctl._port, set()
        write = port.write

        def record(data):
            users.add(threading.current_thread() is threading.main_thread())
            write(data)

        port.write = record
        await power_on(pilot)
        await pilot.pause(0.3)
        await press(pilot, "space")
        await wait_for(pilot, lambda: us(opened, "A") == 0)
        assert users == {False}


async def test_nothing_is_redrawn_while_nothing_changes(opened, monkeypatch):
    """Redrawing everything ten times a second used all of the Pi's processor."""
    async with opened.run_test(size=SIZE) as pilot:
        await power_on(pilot)
        await pilot.pause(0.5)
        drawn, update = [], Static.update
        monkeypatch.setattr(Static, "update", lambda self, *a, **k: (drawn.append(self.id), update(self, *a, **k)))
        await pilot.pause(0.5)
        assert drawn == []
        await press(pilot, "right", "minus")
        await wait_for(pilot, lambda: "1732.75" in cell(opened, "B"))
        assert set(drawn) <= {"joint-B", "message"}
