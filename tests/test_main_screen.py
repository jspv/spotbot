"""The main screen, driven by real key presses in a terminal the size of an SSH window."""
import pytest
from ruamel.yaml import YAML

from spotbot.screens.confirm import ConfirmScreen
from spotbot.screens.main import MainScreen
from spotbot.screens.menu import MenuScreen
from spotbot.simulation import SimulatedMaestroPort, SimulatedServoController
from spotbot.spotbot import Spotbot
from spotbot.Widgets.servo_table import ServoRow

SIZE = (80, 24)


def us(app, letter):
    return app.servos[letter].position_us


def messages(app):
    return " ".join(n.message for n in app._notifications)


async def press(pilot, *keys):
    for key in keys:
        await pilot.press(key)
        await pilot.pause()


async def power_on(pilot):
    await press(pilot, "backslash", "y")
    assert pilot.app.bank.powered


async def start(pilot, letter):
    await press(pilot, letter, "equals_sign", "y")
    await pilot.app.workers.wait_for_complete()
    await pilot.pause()


async def test_select_start_and_adjust_by_keyboard(app):
    async with app.run_test(size=SIZE) as pilot:
        await power_on(pilot)
        await start(pilot, "a")
        assert us(app, "A") == 540
        await press(pilot, "full_stop", "i", "x", "up")
        assert us(app, "A") == 550
        await press(pilot, "down", "down")
        assert us(app, "A") == 540  # held at its limit


async def test_capital_letters_select_too(app):
    async with app.run_test(size=SIZE) as pilot:
        await press(pilot, "B")
        assert app.screen.selection == ["B"]
        await press(pilot, "b")
        assert app.screen.selection == []


async def test_up_does_not_move_a_servo_that_is_off(app):
    async with app.run_test(size=SIZE, notifications=True) as pilot:
        await power_on(pilot)
        await start(pilot, "b")
        await press(pilot, "m", "a", "up")
        assert app.screen.selection == ["B", "A"]
        assert us(app, "A") == 0 and us(app, "B") == 1737.75
        assert "A is off" in messages(app)


async def test_declining_power_leaves_it_off(app):
    async with app.run_test(size=SIZE) as pilot:
        await press(pilot, "backslash")
        assert isinstance(app.screen, ConfirmScreen)
        await press(pilot, "n")
        assert not app.bank.powered and isinstance(app.screen, MainScreen)


async def test_enter_on_a_question_means_no(app):
    async with app.run_test(size=SIZE) as pilot:
        await press(pilot, "backslash", "enter")
        assert not app.bank.powered and isinstance(app.screen, MainScreen)


async def test_backslash_cuts_power_without_asking(app):
    async with app.run_test(size=SIZE) as pilot:
        await power_on(pilot)
        await start(pilot, "a")
        await press(pilot, "backslash")
        assert not app.bank.powered and us(app, "A") == 0


async def test_home_without_power_explains_itself(app):
    async with app.run_test(size=SIZE, notifications=True) as pilot:
        await start(pilot, "a")
        assert us(app, "A") == 0 and "power is off" in messages(app)


async def test_home_with_no_selection_starts_every_servo(app, monkeypatch):
    monkeypatch.setattr("spotbot.screens.main.START_GAP", 0)
    async with app.run_test(size=SIZE) as pilot:
        await power_on(pilot)
        await press(pilot, "equals_sign", "y")
        await app.workers.wait_for_complete()
        assert all(us(app, letter) for letter in app.servos)


async def test_zero_switches_the_selected_servo_off(app):
    async with app.run_test(size=SIZE) as pilot:
        await power_on(pilot)
        await start(pilot, "a")
        await press(pilot, "0")
        assert us(app, "A") == 0


async def test_degree_mode_needs_measured_angles(app):
    async with app.run_test(size=SIZE, notifications=True) as pilot:
        await power_on(pilot)
        await start(pilot, "b")
        await press(pilot, "full_stop", "m", "up")
        assert us(app, "B") == 1727.75 and "B has no measured angles" in messages(app)
        servo = app.servos["B"]
        servo.angle1_us, servo.angle1_deg = 1727.75, 0.0
        servo.angle2_us, servo.angle2_deg = 1083.35, 90.0
        await press(pilot, "full_stop", "n", "5", "up")
        assert servo.position_angle == pytest.approx(5.0, abs=0.05)


async def test_quit_cuts_power(app):
    async with app.run_test(size=SIZE) as pilot:
        await power_on(pilot)
        await start(pilot, "a")
        await press(pilot, "q", "y")
    assert not app.bank.powered and us(app, "A") == 0


def test_crash_cuts_power(app):
    async def crash(pilot):
        await power_on(pilot)
        await start(pilot, "a")
        app.screen.action_nudge = lambda direction: 1 / 0
        await pilot.press("up")

    app.run(headless=True, size=SIZE, auto_pilot=crash)
    assert app.return_code != 0
    assert not app.relay.is_active() and us(app, "A") == 0


async def test_silent_maestro_cuts_power_while_running(app):
    async with app.run_test(size=SIZE, notifications=True) as pilot:
        await power_on(pilot)
        app.servo_ctl._port.silent = True
        await pilot.pause(0.4)
        assert not app.bank.powered and "did not answer" in messages(app)


async def test_unavailable_menu_items_do_nothing(app):
    async with app.run_test(size=SIZE) as pilot:
        await press(pilot, "full_stop")
        for key in ("c", "l", "d", "a", "e"):
            await press(pilot, key)
            assert isinstance(app.screen, MenuScreen)
        await press(pilot, "escape")
        assert isinstance(app.screen, MainScreen)


async def test_menu_works_with_arrows_and_goes_back(app):
    async with app.run_test(size=SIZE) as pilot:
        await press(pilot, "full_stop", "i", "q")
        assert app.screen.title_text == "Main Menu"
        await press(pilot, "enter")  # first available entry: change increment
        assert app.screen.title_text == "Servo Increment (µs)"


async def test_save_config_writes_the_file(app, configs):
    async with app.run_test(size=SIZE) as pilot:
        app.servos["A"].min_us = 541
        await press(pilot, "full_stop", "s")
    assert YAML().load((configs / "servo_config.yml").read_text())["A"]["min_us"] == 541


async def test_failed_save_is_reported(app, monkeypatch):
    def fail():
        raise OSError("disk full")

    monkeypatch.setattr(app.servo_configfile, "save", fail)
    async with app.run_test(size=SIZE, notifications=True) as pilot:
        await press(pilot, "full_stop", "s")
        assert "disk full" in messages(app)


async def test_all_servos_and_power_state_fit_80x24(app):
    async with app.run_test(size=SIZE) as pilot:
        await pilot.pause()
        rows = list(app.screen.query(ServoRow))
        status = app.screen.query_one("#status")
        footer = app.screen.query_one("Footer")
        assert len(rows) == 12
        for widget in [*rows, status]:
            assert app.screen.region.contains_region(widget.region)
            assert widget.region.bottom <= footer.region.y
        assert "Servo Relay: Off" in str(status.render())


@pytest.mark.parametrize("fault", ["silent", "no port"])
def test_unreachable_maestro_exits_with_a_message(configs, monkeypatch, fault):
    def open_port(self, **settings):
        if fault == "no port":
            raise OSError("no such device")
        port = SimulatedMaestroPort()
        port.silent = True
        return port

    monkeypatch.setattr(SimulatedServoController, "_open_port", open_port)
    with pytest.raises(SystemExit, match="Maestro did not answer"):
        Spotbot(["-t"])
